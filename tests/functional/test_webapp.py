# -*- coding: utf-8 -*-
"""Camada web da aplicacao (CR-021e): URL, registro e rotas expostas, hooks de seguranca e csrf_field.

As saidas esperadas do URL e do campo CSRF sao as do web2py, gravadas antes de o gluon sair do
repositorio (CR-021f1).
"""
import io
import logging
import os
import sys
import types
import unittest
from unittest import mock

from tests.support import _testenv  # noqa: F401 - ajusta sys.path (src/ e a raiz da aplicacao)

APP_DIR = _testenv.APP_DIR
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from sss.config import app_context  # noqa: E402
from sss.web.framework import HTTP, Context, Markup, Request, Response, Route, Session  # noqa: E402

from sss.web.app import bootstrap, context, security  # noqa: E402

LOG = logging.getLogger("sss_test_webapp")
LOG.addHandler(logging.NullHandler())
LOG.propagate = False


def _context(controller="tickets", function="index", extension="html", method="GET", body=b"",
             **environ):
    env = {"REQUEST_METHOD": method, "QUERY_STRING": "", "wsgi.input": io.BytesIO(body),
           "CONTENT_LENGTH": str(len(body)), "CONTENT_TYPE": "application/x-www-form-urlencoded",
           "wsgi.url_scheme": "http", "REMOTE_ADDR": "10.0.0.1",
           "PATH_INFO": "/%s/%s/%s" % (context.APPLICATION, controller, function)}
    env.update(environ)
    route = Route(controller, function, extension, [])
    return Context(Request(env, route, 1 << 20), Response(), Session(), route)


class UrlTest(unittest.TestCase):
    """URL da aplicacao: mesmas regras do web2py, Markup seguro."""

    # Saida do gluon.html.URL do web2py numa requisicao tickets/index; {ext} e '' em html e '.load'
    # numa requisicao .load (estatico e extension=False nunca levam extensao).
    CASES = (
        (("static", "img/icons.svg"), {}, "/script_scheduling_service/static/img/icons.svg"),
        (("dev", "components"), {}, "/script_scheduling_service/dev/components{ext}"),
        (("detail",), {}, "/script_scheduling_service/tickets/detail{ext}"),
        ((), dict(c="default", f="index"), "/script_scheduling_service/default/index{ext}"),
        ((), dict(c="tickets", f="detail", args=[17]), "/script_scheduling_service/tickets/detail{ext}/17"),
        ((), dict(c="tickets", f="index", vars={"page": 2, "status": ["A", "B"]}, anchor="x"),
         "/script_scheduling_service/tickets/index{ext}?page=2&status=A&status=B#x"),
        ((), dict(c="tickets", f="detail", args=[1], extension=False),
         "/script_scheduling_service/tickets/detail/1"),
    )

    def test_parity_with_web2py(self):
        """Posicionais, keywords e extensao herdada da requisicao, iguais ao gluon.html.URL."""
        for extension in ("html", "load"):
            context.bind(_context(extension=extension))
            suffix = "" if extension == "html" else "." + extension
            for args, kwargs, expected in self.CASES:
                with self.subTest(extension=extension, args=args, kwargs=kwargs):
                    self.assertEqual(context.URL(*args, **kwargs), expected.format(ext=suffix))

    def test_markup_is_safe_with_hostile_input(self):
        """Markup (como o SafeString do web2py), sem nada que exija escape nas partes variaveis."""
        context.bind(_context())
        hostile = '"><script>alert(1)</script>\'&#'
        value = context.URL(c="tickets", f="detail", args=[hostile], vars={hostile: hostile},
                            anchor=hostile)
        self.assertIsInstance(value, Markup)
        for char in '<>"\'':
            self.assertNotIn(char, value)
        self.assertEqual(value.count("#"), 1, "so o separador da ancora")

    def test_names_out_of_format_are_refused(self):
        """Controller, funcao ou caminho estatico fora do formato: ValueError (nunca Markup)."""
        context.bind(_context())
        cases = (
            (("static", "../x.js"), {}),
            (("static", 'a"b.js'), {}),
            ((), {"c": "Tickets", "f": "index"}),
            ((), {"c": "tickets", "f": "in dex"}),
            (("outra_app", "c", "f"), {}),
        )
        for args, kwargs in cases:
            with self.subTest(args=args, kwargs=kwargs):
                with self.assertRaises(ValueError):
                    context.URL(*args, **kwargs)


class RegistryTest(unittest.TestCase):
    """Registro dos controllers e rotas expostas."""

    @staticmethod
    def _cfg():
        return types.SimpleNamespace(app=types.SimpleNamespace(name="web0001"))

    def test_registry_matches_files(self):
        """Todo controllers/*.py esta no registro, o dev inclusive quando o arquivo existe (CR-032, D11)."""
        files = {name[:-3] for name in os.listdir(os.path.join(_testenv.WEB_DIR, "controllers"))
                 if name.endswith(".py") and name != "__init__.py"}
        self.assertEqual(set(bootstrap.controllers(self._cfg())), files)

    def test_dev_without_file_is_not_registered(self):
        """Instalado pelo pacote (sem controllers/dev.py): o servidor sobe sem a rota dev."""
        with mock.patch.object(bootstrap, "DEV_CONTROLLER", os.path.join(APP_DIR, "nao_existe.py")):
            self.assertNotIn("dev", bootstrap.controllers(self._cfg()))

    def test_cr032_dev_screen_and_dev_marks(self):
        """CR-032 (D11): a tela /dev responde 404 sem a pasta dev/; o layout marca o DEV pelo <TIPO>
        (titulo [DEV] e cabecalho sss-header-dev), sem depender de sss_env (revisao do CR-032, achado 14)."""
        from sss.web.controllers import dev  # pylint: disable=import-outside-toplevel
        from sss.config import sss_config  # pylint: disable=import-outside-toplevel
        with mock.patch.object(sss_config, "has_dev_dir", return_value=False):
            with self.assertRaises(HTTP) as raised:
                dev._require_dev()
        self.assertEqual(raised.exception.status, 404)
        with mock.patch.object(sss_config, "has_dev_dir", return_value=True):
            self.assertIsNone(dev._require_dev())
        with open(os.path.join(_testenv.WEB_DIR, "templates", "layout.html"), encoding="utf-8") as f:
            layout = f.read()
        self.assertIn("{{if response.env_label == 'DEV':}}[DEV] {{pass}}", layout)
        self.assertIn("sss-header{{if response.env_label == 'DEV':}} sss-header-dev{{pass}}", layout)
        self.assertNotIn("sss_env", layout)

    def test_only_module_functions_are_actions(self):
        """Nome importado (redirect, URL, HTTP, guardas) nunca vira rota; privada e com parametro tambem nao."""
        registry = bootstrap.controllers(self._cfg())
        imported = {"redirect", "URL", "HTTP", "request", "response", "session"}
        for name, module in registry.items():
            exposed = bootstrap.actions(module)
            with self.subTest(controller=name):
                self.assertTrue(exposed, "controller sem action")
                self.assertFalse(imported & set(exposed))
                self.assertFalse([a for a in exposed if a.startswith("_")])
                for function in exposed.values():
                    self.assertEqual(function.__module__, module.__name__)

    def test_resolver(self):
        """Rota conhecida devolve a action sem argumentos; desconhecida, None."""
        with mock.patch.object(bootstrap, "DEV_CONTROLLER", os.path.join(APP_DIR, "nao_existe.py")):
            resolve = bootstrap.make_resolver(bootstrap.controllers(self._cfg()))
        self.assertIsNone(resolve(Route("default", "redirect", "html", [])))
        self.assertIsNone(resolve(Route("dev", "shell", "html", [])), "pacote sem controllers/dev.py")
        self.assertIsNone(resolve(Route("nada", "index", "html", [])))
        self.assertTrue(callable(resolve(Route("default", "login", "html", []))))


class SecurityHooksTest(unittest.TestCase):
    """Hooks de seguranca sem banco (sessao sem login)."""

    def setUp(self):
        previous = app_context.get_config()
        self.addCleanup(app_context.set_config, previous)
        self.cfg = types.SimpleNamespace(
            app=types.SimpleNamespace(name="web0001"),
            storage=types.SimpleNamespace(
                work_dir_retention_days=365, shared_base_dir="/tmp/shared",
                upload_max_size_mb=20, script_upload_max_size_mb=15,
            ),
            web=types.SimpleNamespace(allowed_origins=("https://sss",),
                                      trusted_proxies=(), session_idle_timeout_s=1800,
                                      session_max_hours=12))
        app_context.set_config(self.cfg)
        patcher = mock.patch.object(security, "log", return_value=LOG)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_headers_on_every_response(self):
        """after_request aplica CSP e os demais cabecalhos; sem usuario, sem no-store."""
        ctx = _context()
        security.before_request(ctx)
        security.after_request(ctx)
        for name, value in security.SECURITY_HEADERS.items():
            self.assertEqual(ctx.response.headers[name], value)
        self.assertNotIn("Cache-Control", ctx.response.headers)
        self.assertTrue(ctx.session.csrf_token, "token CSRF criado na primeira visita")
        from sss.config import sss_config  # pylint: disable=import-outside-toplevel
        self.assertEqual(ctx.response.sss_version, sss_config.SSS_VERSION, "rodape com a versao do pacote")
        self.assertEqual(ctx.response.env_label, sss_config.env_label(), "CR-028 (D12): faixa e rodape")

    def test_post_size_origin_and_csrf(self):
        """POST acima do limite: 413; Origin de fora: 403; token errado ou ausente: 403; certo passa."""
        ctx = _context(
            method="POST",
            CONTENT_LENGTH=str(security.DEFAULT_POST_MAX_BYTES + security.POST_MARGIN_BYTES + 1),
        )
        with self.assertRaises(HTTP) as raised:
            security.before_request(ctx)
        self.assertEqual(raised.exception.status, 413)
        for origin, token, status in (("https://outro", "t", 403), ("https://sss", "x", 403),
                                      ("https://sss", "", 403), ("https://sss", "t", None)):
            with self.subTest(origin=origin, token=token):
                ctx = _context(method="POST", body=("_csrf=%s" % token).encode(), HTTP_ORIGIN=origin)
                ctx.session.csrf_token = "t"
                if status is None:
                    security.before_request(ctx)
                    continue
                with self.assertRaises(HTTP) as raised:
                    security.before_request(ctx)
                self.assertEqual(raised.exception.status, status)

    def test_fase2_limite_grande_so_no_envio_do_modulo_upload(self):
        """Fase 2: upload/send aceita upload_max_size_mb com sessao logada; demais rotas, 10 MiB."""
        margin = security.POST_MARGIN_BYTES
        default_lim = security.DEFAULT_POST_MAX_BYTES
        upload_lim = 20 * 1024 * 1024
        self.assertEqual(security.max_body_bytes(), upload_lim + margin)
        self.assertEqual(security.body_limit("upload", "send"), upload_lim + margin)
        self.assertEqual(security.body_limit("script_files", "send"), 15 * 1024 * 1024 + margin)
        self.assertEqual(
            security.body_limit("script_files", "send", logged=False),
            default_lim + margin,
        )
        self.assertEqual(security.body_limit("default", "login"), default_lim + margin)
        self.assertEqual(security.body_limit("upload", "send", logged=False), default_lim + margin,
                         "sem login, o envio grande nem chega a ser lido")
        ctx = _context(controller="default", function="login", method="POST",
                       CONTENT_LENGTH=str(default_lim + margin + 1))
        with self.assertRaises(HTTP) as raised:
            security.before_request(ctx)
        self.assertEqual(raised.exception.status, 413, "login nao herda o limite grande")
        ctx = _context(controller="upload", function="send", method="POST",
                       CONTENT_LENGTH=str(default_lim + margin + 1))
        with self.assertRaises(HTTP) as raised:
            security.before_request(ctx)
        self.assertEqual(raised.exception.status, 413, "sem sessao logada: limite padrao")
        logged = _context(controller="upload", function="send", method="POST",
                          CONTENT_LENGTH=str(default_lim + margin + 1))
        logged.session.user_id = 7
        with mock.patch.object(security, "_revalidate"), self.assertRaises(HTTP) as raised:
            security.before_request(logged)
        self.assertEqual(raised.exception.status, 403, "logado: passa do tamanho e para no CSRF")
        ctx = _context(controller="upload", function="send", method="POST",
                       CONTENT_LENGTH=str(upload_lim + margin + 1))
        with self.assertRaises(HTTP) as raised:
            security.before_request(ctx)
        self.assertEqual(raised.exception.status, 413)
        self.assertEqual(security.upload_dir(self.cfg), os.path.join(
            security.sss_config.VAR_DIR, "web0001", "tmp"))

    def test_cr032_own_host_origin_and_secure_cookie_only_on_https(self):
        """CR-032 (D11): o proprio Host vale como origem, e o cookie e Secure so sob HTTPS, em DEV e PROD."""
        ctx = _context(method="POST", body=b"_csrf=t", HTTP_ORIGIN="http://sss-dev:18000", HTTP_HOST="sss-dev:18000")
        ctx.session.csrf_token = "t"
        security.before_request(ctx)
        ctx = _context(method="POST", body=b"_csrf=t", HTTP_ORIGIN="http://outro:18000", HTTP_HOST="sss-dev:18000")
        ctx.session.csrf_token = "t"
        with self.assertRaises(HTTP) as raised:
            security.before_request(ctx)
        self.assertEqual(raised.exception.status, 403)
        self.assertFalse(security.secure_cookie(types.SimpleNamespace(is_https=False)))
        self.assertTrue(security.secure_cookie(types.SimpleNamespace(is_https=True)))

    def test_csrf_header_for_fetch(self):
        """fetch manda o token no X-CSRF-Token (sem corpo de formulario)."""
        ctx = _context(method="POST", body=b"{}", CONTENT_TYPE="application/json",
                       HTTP_ORIGIN="https://sss", HTTP_X_CSRF_TOKEN="t")
        ctx.session.csrf_token = "t"
        security.before_request(ctx)

    def test_csrf_field_like_web2py(self):
        """Mesmo HTML do INPUT do web2py, com o token escapado, e como Markup."""
        ctx = _context()
        context.bind(ctx)
        ctx.session.csrf_token = 'a"b<c'
        field = security.csrf_field()
        self.assertIsInstance(field, Markup)
        # Saida do INPUT(_type="hidden", _name="_csrf", _value='a"b<c').xml() do web2py.
        self.assertEqual(field, '<input name="_csrf" type="hidden" value="a&quot;b&lt;c" />')

    def test_guards_without_login(self):
        """Sem usuario: require_login manda ao login (303) com next; text pega o ultimo valor."""
        ctx = _context(controller="tickets", function="index", QUERY_STRING="page=2")
        security.before_request(ctx)
        with self.assertRaises(HTTP) as raised:
            security.require_login()
        self.assertEqual(raised.exception.status, 303)
        self.assertIn("next=%2Fscript_scheduling_service%2Ftickets%2Findex%3Fpage%3D2",
                      raised.exception.headers["Location"])
        self.assertEqual(security.text(["a", "bcdef"], 3), "bcd")
        self.assertIsNone(security.text(None, 3))

    def test_upload_controllers_nao_truncam_entradas_acima_do_limite(self):
        """AGENTS §3.4: nome > 80 / caminho > 500 e nome de pasta/arquivo > 255 sao recusados."""
        import shutil  # pylint: disable=import-outside-toplevel
        import tempfile  # pylint: disable=import-outside-toplevel
        from sss.core import rbac  # pylint: disable=import-outside-toplevel
        from sss.core import security as core_sec  # pylint: disable=import-outside-toplevel
        from sss.persistence import repo_factory  # pylint: disable=import-outside-toplevel
        from sss.services import admin_upload_dirs_service, upload_explorer_service  # pylint: disable=import-outside-toplevel
        from sss.web.controllers import admin_upload_dirs, upload  # pylint: disable=import-outside-toplevel

        tmp = tempfile.mkdtemp(prefix="sss_upl_ctl_")
        self.addCleanup(shutil.rmtree, tmp, True)
        p_iter = mock.patch.object(core_sec, "ITERATIONS", 1000)
        p_iter.start()
        self.addCleanup(p_iter.stop)
        p_pwd = mock.patch.dict(os.environ, {repo_factory.ENV_DEV_PASSWORD: "senha-dev-teste-123"})
        p_pwd.start()
        self.addCleanup(p_pwd.stop)
        p_log = mock.patch.object(security, "log", return_value=LOG)
        p_log.start()
        self.addCleanup(p_log.stop)
        repo_factory.configure({"app": {"data_backend": "FAKE"}})
        repo_factory.reset_singletons()
        self.addCleanup(repo_factory.reset_singletons)
        self.addCleanup(repo_factory.configure, None)

        upl_repo = repo_factory.get("upload_dirs")
        adm_svc = admin_upload_dirs_service.AdminUploadDirsService(upl_repo, tmp, LOG)
        exp_svc = upload_explorer_service.UploadExplorerService(upl_repo, tmp, 1024 * 1024, LOG)
        admin_ctx = rbac.user_context({
            "user_id": 1, "login": "admin", "profile_id": 1,
            "active_user": "Y", "active_profile": "Y", "is_admin": "Y",
            "perm_version": 1,
            "features": ["MANAGE_UPLOAD_DIRS", "UPLOAD_ACCESS"],
            "environments": [], "scripts": [],
        })

        # (1) admin_upload_dirs.save nao trunca name (> 80) nem path (> 500): rejeita no service
        long_name = "A" * 81
        long_path = "/" + ("x" * 505)
        req_ctx = _context(controller="admin_upload_dirs", function="save", method="POST",
                           body=b"_csrf=t")
        req_ctx.session.csrf_token = "t"
        req_ctx.request.post_vars.update({
            "code": "CARGA_TESTE", "name": long_name, "path": long_path,
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
        })
        context.bind(req_ctx)
        with mock.patch.object(admin_upload_dirs, "_require_func", return_value=admin_ctx), \
                mock.patch.object(admin_upload_dirs.service, "_service", return_value=adm_svc):
            page = admin_upload_dirs.save()
        self.assertEqual(page["errors"].get("name"), admin_upload_dirs_service.MSG_NAME_LENGTH)
        self.assertEqual(page["errors"].get("path"), admin_upload_dirs_service.MSG_PATH_LENGTH)

        # (2) upload.download nao trunca nome > 255: upload_area.validate_entry_name recusa (400)
        area = os.path.join(tmp, "carga")
        os.mkdir(area, 0o750)
        row = upl_repo.insert({
            "code": "CARGA", "name": "Carga", "path": area,
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "Y", "active": "Y",
        }, actor="admin")
        dl_ctx = _context(controller="upload", function="download", method="GET")
        dl_ctx.request.get_vars.update({"dir_id": str(row["id"]), "subpath": "", "name": "z" * 256})
        context.bind(dl_ctx)
        with mock.patch.object(upload, "_require_func", return_value=admin_ctx), \
                mock.patch.object(upload.explorer, "_service", return_value=exp_svc):
            with self.assertRaises(HTTP) as raised:
                upload.download()
        self.assertEqual(raised.exception.status, 400)


class ScriptFilesControllerTest(unittest.TestCase):
    """Fluxo HTTP dos controllers script_files/* e pre-preenchimento em admin_scripts/form."""

    def setUp(self):
        import shutil  # pylint: disable=import-outside-toplevel
        import tempfile  # pylint: disable=import-outside-toplevel
        from sss.core import rbac  # pylint: disable=import-outside-toplevel
        from sss.core import security as core_sec  # pylint: disable=import-outside-toplevel
        from sss.persistence import repo_factory  # pylint: disable=import-outside-toplevel
        from sss.services import script_files_service  # pylint: disable=import-outside-toplevel

        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="sss_sf_ctl_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.script_root = os.path.join(self.tmp, "scripts_ambiente")
        os.mkdir(self.script_root, 0o750)
        previous = app_context.get_config()
        self.addCleanup(app_context.set_config, previous)
        app_context.set_config(types.SimpleNamespace(
            app=types.SimpleNamespace(name="web0001"),
            storage=types.SimpleNamespace(
                script_base_dir=self.script_root,
                script_upload_max_size_mb=5,
                upload_max_size_mb=20,
            ),
            web=types.SimpleNamespace(
                allowed_origins=("https://sss",),
                trusted_proxies=(),
                session_idle_timeout_s=1800,
                session_max_hours=12,
            ),
        ))
        p_iter = mock.patch.object(core_sec, "ITERATIONS", 1000)
        p_iter.start()
        self.addCleanup(p_iter.stop)
        p_pwd = mock.patch.dict(os.environ, {repo_factory.ENV_DEV_PASSWORD: "senha-dev-teste-123"})
        p_pwd.start()
        self.addCleanup(p_pwd.stop)
        p_log = mock.patch.object(security, "log", return_value=LOG)
        p_log.start()
        self.addCleanup(p_log.stop)
        repo_factory.configure({"app": {"data_backend": "FAKE"}})
        repo_factory.reset_singletons()
        self.addCleanup(repo_factory.reset_singletons)
        self.addCleanup(repo_factory.configure, None)

        self.catalog = repo_factory.get("catalog")
        self.audit = repo_factory.get("audit")
        self.svc = script_files_service.ScriptFilesService(
            self.catalog, self.audit, self.script_root, 5 * 1024 * 1024, LOG
        )
        self.admin_ctx = rbac.user_context({
            "user_id": 1, "login": "admin", "profile_id": 1,
            "active_user": "Y", "active_profile": "Y", "is_admin": "Y",
            "perm_version": 1,
            "features": ["MANAGE_SCRIPT_FILES", "MANAGE_SCRIPTS"],
            "environments": [], "scripts": [],
        })
        self.op_ctx = rbac.user_context({
            "user_id": 2, "login": "op.prod", "profile_id": 2,
            "active_user": "Y", "active_profile": "Y", "is_admin": "N",
            "perm_version": 1,
            "features": ["EXEC_SCRIPT", "VIEW_LOGS"],
            "environments": ["PRODUCAO"], "scripts": [1],
        })

    def test_fluxo_completo_script_files_controllers_e_prefill_admin_scripts(self):
        import json  # pylint: disable=import-outside-toplevel
        import zipfile  # pylint: disable=import-outside-toplevel
        from sss.web.controllers import admin_scripts, script_files  # pylint: disable=import-outside-toplevel

        def _uploaded(filename, content):
            return types.SimpleNamespace(filename=filename, file=io.BytesIO(content))

        # 1) Nao-admin sem MANAGE_SCRIPT_FILES recebe 403.
        ctx_denied = _context(controller="script_files", function="index", method="GET")
        context.bind(ctx_denied)
        with mock.patch("sss.web.app.security.require_login", return_value=self.op_ctx), \
                self.assertRaises(HTTP) as raised:
            script_files.index()
        self.assertEqual(raised.exception.status, 403)

        with mock.patch.object(script_files.service, "_service", return_value=self.svc):
            # 2) mkdir cria pasta.
            ctx_mk = _context(controller="script_files", function="mkdir", method="POST", body=b"_csrf=t")
            ctx_mk.session.csrf_token = "t"
            ctx_mk.request.post_vars.update({"subpath": "", "folder_name": "lote"})
            context.bind(ctx_mk)
            with mock.patch.object(script_files, "_require_func", return_value=self.admin_ctx):
                with self.assertRaises(HTTP) as redir:
                    script_files.mkdir()
            self.assertEqual(redir.exception.status, 303)
            self.assertEqual(ctx_mk.session.flash["kind"], "success")

            # 3) Upload multiplo -> replace gera .bkp/.
            ctx_up = _context(controller="script_files", function="send", method="POST", body=b"_csrf=t")
            ctx_up.session.csrf_token = "t"
            ctx_up.request.post_vars.update({"subpath": "lote", "files": [_uploaded("job.py", b"print(1)\n")]})
            context.bind(ctx_up)
            with mock.patch.object(script_files, "_require_func", return_value=self.admin_ctx):
                with self.assertRaises(HTTP):
                    script_files.send()
            self.assertEqual(ctx_up.session.flash["kind"], "success")

            ctx_rep = _context(controller="script_files", function="send", method="POST", body=b"_csrf=t")
            ctx_rep.session.csrf_token = "t"
            ctx_rep.request.post_vars.update({
                "subpath": "lote", "replace": "1",
                "files": [_uploaded("job.py", b"print(2)\n"), _uploaded("helper.sh", b"#!/bin/sh\n")],
            })
            context.bind(ctx_rep)
            with mock.patch.object(script_files, "_require_func", return_value=self.admin_ctx):
                with self.assertRaises(HTTP):
                    script_files.send()
            self.assertEqual(ctx_rep.session.flash["kind"], "success")

            # 4) view (JSON) e backups (JSON) + download + download_zip + restore.
            ctx_v = _context(controller="script_files", function="view", method="GET")
            ctx_v.request.get_vars.update({"subpath": "lote", "name": "job.py"})
            context.bind(ctx_v)
            with mock.patch.object(script_files, "_require_func", return_value=self.admin_ctx):
                payload = json.loads(script_files.view())
            self.assertEqual(payload["content"], "print(2)\n")

            ctx_bk = _context(controller="script_files", function="backups", method="GET")
            ctx_bk.request.get_vars.update({"subpath": "lote", "name": "job.py"})
            context.bind(ctx_bk)
            with mock.patch.object(script_files, "_require_func", return_value=self.admin_ctx):
                bkp_list = json.loads(script_files.backups())["items"]
            self.assertEqual(len(bkp_list), 1)
            bkp_name = bkp_list[0]["name"]

            ctx_dl = _context(controller="script_files", function="download", method="GET")
            ctx_dl.request.get_vars.update({"subpath": "lote", "name": "job.py"})
            context.bind(ctx_dl)
            with mock.patch.object(script_files, "_require_func", return_value=self.admin_ctx):
                self.assertEqual(b"".join(script_files.download()), b"print(2)\n")

            ctx_zip = _context(controller="script_files", function="download_zip", method="GET")
            ctx_zip.request.get_vars.update({"subpath": "lote"})
            context.bind(ctx_zip)
            with mock.patch.object(script_files, "_require_func", return_value=self.admin_ctx):
                zip_bytes = b"".join(script_files.download_zip())
            with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
                self.assertEqual(sorted(zf.namelist()), ["helper.sh", "job.py"])

            ctx_rs = _context(controller="script_files", function="restore", method="POST", body=b"_csrf=t")
            ctx_rs.session.csrf_token = "t"
            ctx_rs.request.post_vars.update({"subpath": "lote", "backup_name": bkp_name})
            context.bind(ctx_rs)
            with mock.patch.object(script_files, "_require_func", return_value=self.admin_ctx):
                with self.assertRaises(HTTP):
                    script_files.restore()
            self.assertEqual(ctx_rs.session.flash["kind"], "success")

            # 5) index lista com vinculo e bloqueia delete quando script ativo aponta para o arquivo.
            self.catalog.scripts_insert({
                "name": "Job Lote", "description": "d", "interpreter": "python3",
                "path_file": "lote/job.py", "param_type": "NONE",
                "max_parallel_env": 1, "timeout_s": 60, "active": "Y",
            }, actor="admin")
            ctx_idx = _context(controller="script_files", function="index", method="GET")
            ctx_idx.request.get_vars.update({"subpath": "lote"})
            context.bind(ctx_idx)
            with mock.patch.object(script_files, "_require_func", return_value=self.admin_ctx):
                page = script_files.index()
            self.assertIsNone(page["error"])
            self.assertEqual([f["name"] for f in page["view"]["files"]], ["helper.sh", "job.py"])

            ctx_del = _context(controller="script_files", function="delete", method="POST", body=b"_csrf=t")
            ctx_del.session.csrf_token = "t"
            ctx_del.request.post_vars.update({"subpath": "lote", "name": "job.py"})
            context.bind(ctx_del)
            with mock.patch.object(script_files, "_require_func", return_value=self.admin_ctx):
                with self.assertRaises(HTTP):
                    script_files.delete()
            self.assertEqual(ctx_del.session.flash["kind"], "error")
            self.assertIn("Job Lote", ctx_del.session.flash["message"])

        # 6) Pre-preenchimento em admin_scripts/form?path_file=...&interpreter=...
        ctx_form = _context(controller="admin_scripts", function="form", method="GET")
        ctx_form.request.get_vars.update({"path_file": "lote/helper.sh", "interpreter": "bash"})
        context.bind(ctx_form)
        form_data = {"id": None, "path_file": "", "interpreter": "python3"}
        with mock.patch.object(admin_scripts, "_require_func", return_value=self.admin_ctx), \
                mock.patch.object(admin_scripts.service, "form", return_value=form_data), \
                mock.patch.object(admin_scripts.rbac, "has_feature", return_value=True):
            form_ctx = admin_scripts.form()
        self.assertEqual(form_ctx["scr"]["path_file"], "lote/helper.sh")
        self.assertEqual(form_ctx["scr"]["interpreter"], "bash")
        self.assertTrue(form_ctx["can_manage_script_files"])


class RunWebCheckTest(unittest.TestCase):
    """scripts/run_web.py --check: confere a configuracao sem abrir a porta (CR-021e2)."""

    def setUp(self):
        from sss.cli import run_web  # pylint: disable=import-outside-toplevel
        self.run_web = run_web
        cfg = types.SimpleNamespace(app=types.SimpleNamespace(name="web0001"))
        for name, value in (("load_config", mock.Mock(return_value=cfg)),
                            ("make_app", mock.Mock())):
            patcher = mock.patch.object(run_web.bootstrap, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(run_web, "make_server")
        self.make_server = patcher.start()
        self.addCleanup(patcher.stop)

    def test_check_prints_ok_and_never_opens_the_port(self):
        """Configuracao valida: CONFIG_OK com o ambiente, saida 0, make_server nunca chamado."""
        with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(self.run_web.main(["--check", "--config", "x.ini"]), 0)
        self.assertEqual(out.getvalue().strip(), "CONFIG_OK ambiente=%s" % self.run_web.sss_config.env_label())
        self.run_web.bootstrap.load_config.assert_called_once_with("x.ini")
        self.make_server.assert_not_called()

    def test_check_with_invalid_config(self):
        """Configuracao invalida: saida 2, sem CONFIG_OK."""
        self.run_web.bootstrap.load_config.side_effect = self.run_web.sss_config.ConfigError("x")
        with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(self.run_web.main(["--check"]), self.run_web.EXIT_CONFIG)
        self.assertNotIn("CONFIG_OK", out.getvalue())
        self.make_server.assert_not_called()


if __name__ == "__main__":
    unittest.main()
