# -*- coding: utf-8 -*-
"""Testes de masking.py (F2.1): segredos, fluxo em blocos, connect string e filtro de logging."""
from tests.support import _testenv  # noqa: F401

import io
import logging
import time
import unittest

from sss.core import masking


def _stream(masker, chunks):
    f = masking.StreamMasker(masker)
    output = [f.feed(b) for b in chunks]
    output.append(f.finalize())
    return output


class TestMasker(unittest.TestCase):

    def setUp(self):
        self.m = masking.Masker()

    def test_segredo_inteiro(self):
        self.m.register("S3gr3d0Forte")
        self.assertEqual(self.m.mask("senha=S3gr3d0Forte fim S3gr3d0Forte"), "senha=**** fim ****")

    def test_vazio_e_nao_str_ignorados(self):
        self.m.register("")
        self.m.register(None)
        self.m.register(12345)
        self.assertEqual(self.m.mask("abc 12345"), "abc 12345")
        self.assertEqual(self.m.max_len, 0)

    def test_short_registered_secrets_are_masked(self):
        for secret in ("x", "yz", "abc"):
            masker = masking.Masker()
            masker.register(secret)
            self.assertNotIn(secret, masker.mask("[%s]" % secret))

    def test_registered_delimiter_does_not_expose_other_connections(self):
        self.m.register("@")
        text = self.m.mask("user/HiddenPassword@server")
        self.assertNotIn("HiddenPassword", text)

    def test_connection_password_with_spaces_and_at_sign(self):
        text = self.m.mask("user/Hidden@First Second@server\n")
        self.assertNotIn("Hidden", text)
        self.assertNotIn("First", text)
        self.assertNotIn("Second", text)

    def test_partial_connection_after_at_sign_hides_tail(self):
        text = self.m.mask("user/Hidden@PrivateSuffix")
        self.assertNotIn("Hidden", text)
        self.assertNotIn("PrivateSuffix", text)

    def test_connection_password_with_unicode_line_separator(self):
        text = self.m.mask(u"user/Hidden\u2028Secret@server\n")
        self.assertNotIn("Hidden", text)
        self.assertNotIn("Secret", text)

    def test_prefixo_comum_mais_longo_vence(self):
        for s in ("abcd", "abcdefgh", "abcdef"):
            self.m.register(s)
        self.assertEqual(self.m.mask("x abcdefgh y abcdef z abcd"), "x **** y **** z ****")
        self.assertEqual(self.m.mask("abcdefghij"), "****ij")

    def test_caracteres_especiais(self):
        self.m.register("a.b*c+(d)")
        self.assertEqual(self.m.mask("[a.b*c+(d)] axbbc"), "[****] axbbc")

    def test_connect_string(self):
        self.assertEqual(self.m.mask("conectando app_prod/Xyz#9@localhost:2424/svc"),
                         "conectando app_prod/****")
        self.assertEqual(self.m.mask("sqlplus -s scott/tiger@ORCL"), "sqlplus -s scott/****")
        self.assertEqual(self.m.mask("/opt/sss/scripts/carga.py"), "/opt/sss/scripts/carga.py")

    def test_nao_str(self):
        self.assertIsNone(self.m.mask(None))
        self.assertEqual(self.m.mask(""), "")


class TestPerformance(unittest.TestCase):

    def test_linha_longa_sem_barra_em_tempo_linear(self):
        # Regressao F8.2: _RE_CONNECT tentava a partir de cada posicao de uma sequencia longa (quadratico).
        m = masking.Masker()
        for text in ("x" * 1048576, "a/" + "b" * 1048576, "ab/" * 300000):
            start = time.monotonic()
            m.mask(text)
            self.assertLess(time.monotonic() - start, 1.0)
        self.assertEqual(m.mask("u=app/Pw12@db:1521/X fat.app/s3nh@//h:1/s x/y"),
                         "u=app/****")


class TestStreamMasker(unittest.TestCase):

    def setUp(self):
        self.m = masking.Masker()
        self.m.register("SEGREDO-123")

    def test_segredo_inteiro_em_um_bloco(self):
        self.assertEqual("".join(_stream(self.m, ["antes SEGREDO-123 depois"])), "antes **** depois")

    def test_cortado_entre_2_blocos(self):
        output = _stream(self.m, ["log: SEGRE", "DO-123 ok"])
        self.assertEqual("".join(output), "log: **** ok")
        for part in output:
            self.assertNotIn("SEGRE", part)

    def test_cortado_entre_3_blocos(self):
        output = _stream(self.m, ["x SEG", "REDO-", "123 y"])
        self.assertEqual("".join(output), "x **** y")
        for part in output:
            self.assertNotIn("SEG", part)

    def test_um_caractere_por_bloco(self):
        text = "a SEGREDO-123 b SEGREDO-123"
        output = _stream(self.m, list(text))
        self.assertEqual("".join(output), "a **** b ****")

    def test_varios_segredos_prefixo_comum(self):
        m = masking.Masker()
        for s in ("token", "token-longo-999"):
            m.register(s)
        output = _stream(m, ["inicio token-lo", "ngo-999 meio tok", "en fim"])
        self.assertEqual("".join(output), "inicio **** meio **** fim")

    def test_cauda_retida_e_finalizar(self):
        f = masking.StreamMasker(self.m)
        # max_len 11: retem 10 caracteres; o corte cai no espaco, fim de token.
        self.assertEqual(f.feed("aa bb 0123456789"), "aa bb ")
        self.assertEqual(f.finalize(), "0123456789")
        self.assertEqual(f.finalize(), "")

    def test_token_longo_retido_ate_o_limite(self):
        f = masking.StreamMasker(self.m)
        chunk = "x" * (masking.MAX_HELD_TOKEN * 3)
        emitted = f.feed(chunk)
        self.assertLessEqual(len(chunk) - len(emitted), masking.MAX_HELD_TOKEN + self.m.max_len)
        self.assertEqual(emitted + f.finalize(), chunk)

    def test_sem_segredos_emite_ate_o_ultimo_token(self):
        m = masking.Masker()
        f = masking.StreamMasker(m)
        self.assertEqual(f.feed("user/pwd@db fim\n"), "user/****\n")
        self.assertEqual(f.feed("parcial"), "")
        self.assertEqual(f.finalize(), "parcial")

    def test_long_secret_does_not_hold_complete_unrelated_line(self):
        masker = masking.Masker()
        masker.register("long-secret-" * 1000)
        stream = masking.StreamMasker(masker)
        self.assertEqual(stream.feed("linha completa\n"), "linha completa\n")

    def test_multiline_secret_is_held_across_complete_line(self):
        masker = masking.Masker()
        masker.register("first-secret\nsecond-secret")
        stream = masking.StreamMasker(masker)
        self.assertNotIn("first-secret", stream.feed("first-secret\n"))
        self.assertNotIn("second-secret", stream.feed("second-secret\n"))
        self.assertNotIn("secret", stream.finalize())

    def test_connect_string_no_fluxo(self):
        output = _stream(self.m, ["conn app/Senha1@HML ok\n"])
        self.assertEqual("".join(output), "conn app/****\n")

    def test_connect_string_cortada_entre_blocos(self):
        for chunks in (["conn app", "/Senha1@HML ok\n"], ["conn app/Sen", "ha1@HML ok\n"],
                       ["conn app/Senha1@", "HML ok\n"], ["conn app/", "Senha1", "@HML ok\n"]):
            for m in (self.m, masking.Masker()):
                output = _stream(m, chunks)
                self.assertEqual("".join(output), "conn app/****\n", chunks)
                for part in output:
                    self.assertNotIn("Sen", part, chunks)

    def test_long_connection_with_at_sign_split_between_blocks(self):
        password = "S" * 700 + "@" + "T" * 700
        connection = "conn user/" + password + "@server:1521/SERVICE\n"
        chunks = [connection[:500], connection[500:1000], connection[1000:]]
        parts = _stream(masking.Masker(), chunks)
        self.assertNotIn("S" * 10, "".join(parts))
        self.assertNotIn("T" * 10, "".join(parts))

    def test_connection_with_spaces_split_between_blocks(self):
        parts = _stream(masking.Masker(), ["conn user/Hidden@First ", "Second@server\n"])
        for secret_part in ("Hidden", "First", "Second"):
            self.assertNotIn(secret_part, "".join(parts))

    def test_connection_at_maximum_password_size(self):
        password = u"á" * 1460 + "@ " + "A" * 8
        self.assertEqual(len(password.encode("utf-8")), 2930)
        connection = "user/" + password + "@server:1521/SERVICE\n"
        parts = _stream(masking.Masker(), [connection[:800], connection[800:1600], connection[1600:]])
        text = "".join(parts)
        self.assertNotIn(u"á" * 10, text)
        self.assertNotIn("A" * 8, text)


class TestLoggingFilter(unittest.TestCase):

    def setUp(self):
        self.m = masking.Masker()
        self.m.register("chave-secreta-1")
        self.buf = io.StringIO()
        self.handler = logging.StreamHandler(self.buf)
        self.handler.setFormatter(logging.Formatter("%(message)s"))
        self.handler.addFilter(masking.logging_filter(self.m))
        self.log = logging.getLogger("test_masking_filtro")
        self.log.propagate = False
        self.log.setLevel(logging.DEBUG)
        self.log.addHandler(self.handler)

    def tearDown(self):
        self.log.removeHandler(self.handler)

    def test_msg(self):
        self.log.info("valor chave-secreta-1")
        self.assertEqual(self.buf.getvalue(), "valor ****\n")

    def test_args_tupla(self):
        self.log.info("a=%s n=%d u=%s", "chave-secreta-1", 7, "x/chave-secreta-1@db")
        self.assertEqual(self.buf.getvalue(), "a=**** n=7 u=x/****\n")

    def test_args_dict(self):
        self.log.info("a=%(a)s", {"a": "chave-secreta-1"})
        self.assertEqual(self.buf.getvalue(), "a=****\n")

    def test_arg_nao_str(self):
        self.log.info("erro: %s", ValueError("falhou com chave-secreta-1"))
        self.assertEqual(self.buf.getvalue(), "erro: falhou com ****\n")

    def test_traceback(self):
        try:
            raise RuntimeError("chave-secreta-1")
        except RuntimeError:
            self.log.exception("falha")
        output = self.buf.getvalue()
        self.assertIn("RuntimeError: ****", output)
        self.assertNotIn("chave-secreta-1", output)

    def test_instalar_idempotente(self):
        lg = logging.getLogger("test_masking_instalar")
        h = logging.StreamHandler(io.StringIO())
        lg.addHandler(h)
        try:
            masking.install_filter_on_handlers(self.m)
            masking.install_filter_on_handlers(self.m)
            self.assertEqual(len(h.filters), 1)
        finally:
            lg.removeHandler(h)

    def test_registro_global(self):
        masking.register_secret("global-segredo-77")
        self.assertEqual(masking.MASKER.mask("x global-segredo-77"), "x ****")


if __name__ == "__main__":
    unittest.main()
