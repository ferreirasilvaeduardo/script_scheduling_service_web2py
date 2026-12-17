# -*- coding: utf-8 -*-
"""Testes de integracao de bin/sss-install.sh (instalacao limpa assistida em 1 comando)."""
from tests.support import _testenv  # noqa: F401

import hashlib
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest

from sss.config import sss_config

BIN = os.path.join(_testenv.APP_DIR, "bin")
INSTALL_SH = os.path.join(BIN, "sss-install.sh")


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


@unittest.skipIf(os.geteuid() == 0, "o instalador recusa root")
class TestSssInstall(unittest.TestCase):

    def setUp(self):
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="sss_test_install_"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.pkg = os.path.join(self.base, "pkg")
        self.dest_base = os.path.join(self.base, "SSS")
        os.makedirs(self.pkg)
        self._build_fake_package()

    def _build_fake_package(self):
        stage = os.path.join(self.base, "stage", "sss-1.0.0-dev")
        os.makedirs(os.path.join(stage, "bin"))
        os.makedirs(os.path.join(stage, "instance", "exemplos"))
        os.makedirs(os.path.join(stage, "scripts"))
        os.makedirs(os.path.join(stage, "src"))
        shutil.copy2(INSTALL_SH, os.path.join(stage, "bin", "sss-install.sh"))
        with open(os.path.join(stage, "README.md"), "w", encoding="utf-8") as f:
            f.write("# SSS\n")
        with open(os.path.join(stage, "scripts", "check_env.py"), "w", encoding="utf-8") as f:
            f.write("print('ok')\n")
        sums = []
        for root, _dirs, files in os.walk(stage):
            for name in sorted(files):
                full = os.path.join(root, name)
                rel = os.path.relpath(full, stage).replace(os.sep, "/")
                sums.append("%s  %s\n" % (_sha256(full), rel))
        with open(os.path.join(stage, "SHA256SUMS"), "w", encoding="utf-8") as f:
            f.writelines(sorted(sums))

        app_tar = os.path.join(self.pkg, "sss-1.0.0-dev.tar.gz")
        with tarfile.open(app_tar, "w:gz") as tar:
            tar.add(stage, arcname="sss-1.0.0-dev")

        util_stage = os.path.join(self.base, "util_stage", "scripts_ambiente", "utilitarios")
        os.makedirs(util_stage)
        with open(os.path.join(util_stage, "exemplo.py"), "w", encoding="utf-8") as f:
            f.write("print('util')\n")
        with open(os.path.join(util_stage, "leia.txt"), "w", encoding="utf-8") as f:
            f.write("doc\n")
        util_tar = os.path.join(self.pkg, "utilitarios.tar.gz")
        with tarfile.open(util_tar, "w:gz") as tar:
            tar.add(
                os.path.join(self.base, "util_stage", "scripts_ambiente"),
                arcname="scripts_ambiente",
            )

        pkg_install = os.path.join(self.pkg, "sss-install.sh")
        shutil.copy2(INSTALL_SH, pkg_install)
        os.chmod(pkg_install, 0o755)

        vars_path = os.path.join(self.pkg, "sss_vars.sh")
        with open(vars_path, "w", encoding="utf-8") as f:
            f.write(
                'SSS_BASE="%s"\n'
                'SSS_TIPOS="DEV PROD"\n'
                'SSS_DB_USER=openrisow\n'
                'SSS_OWNER=openrisow\n'
                'SSS_DSN_DEV="db_dev"\n'
                'SSS_DSN_PROD="db_prod"\n'
                'SSS_PORTA_DEV=18000\n'
                'SSS_PORTA_PROD=18001\n'
                'SSS_WEB=web0001\n'
                'SSS_AGENTES="agente0001 agente0002"\n'
                'SSS_MAX_PARALLEL=25\n'
                'SSS_TZ=America/Sao_Paulo\n'
                'PYTHON="%s"\n'
                'ORACLE_HOME=/opt/oracle/12c\n'
                'SSS_IC_DIR=/opt/oracle/12c/lib\n'
                'SSS_DRIVER_MODE=cx_oracle\n'
                'SSS_LOCALE=en_US.utf8\n'
                'SSS_AMBIENTES="CLONE1 CLONE2 CLONE6 CLONE7 GFPREPROD"\n'
                'sss_tipo() {\n'
                '  T=$1; R=$SSS_BASE/$T/script_scheduling_service\n'
                '  case $T in PROD) PREFIX=tbsprd_;; *) PREFIX=tbsdev_;; esac\n'
                '  eval "PORT=\\$SSS_PORTA_$T; DSN=\\$SSS_DSN_$T"\n'
                '  export T R PREFIX PORT DSN\n'
                '}\n' % (self.dest_base, sys.executable)
            )
        os.chmod(vars_path, 0o600)
        self._write_sums()

    def _write_sums(self):
        with open(os.path.join(self.pkg, "SHA256SUMS"), "w", encoding="utf-8") as f:
            for name in ("sss-1.0.0-dev.tar.gz", "utilitarios.tar.gz",
                         "sss-install.sh", "sss_vars.sh"):
                f.write("%s  %s\n" % (_sha256(os.path.join(self.pkg, name)), name))

    def _run(self, *args, **env_extra):
        env = dict(os.environ)
        env.update(env_extra)
        p = subprocess.run(
            [os.path.join(self.pkg, "sss-install.sh")] + list(args),
            cwd=self.pkg,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=60,
        )
        out = p.stdout.decode("utf-8", "replace")
        err = p.stderr.decode("utf-8", "replace")
        return p.returncode, out, err

    def test_sintaxe_e_recusa_root(self):
        self.assertEqual(subprocess.run(["bash", "-n", INSTALL_SH]).returncode, 0)
        fakebin = os.path.join(self.base, "fakebin")
        os.makedirs(fakebin)
        id_bin = os.path.join(fakebin, "id")
        with open(id_bin, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\necho 0\n")
        os.chmod(id_bin, 0o755)
        code, _out, err = self._run(PATH=fakebin + os.pathsep + os.environ.get("PATH", ""))
        self.assertEqual(code, 1)
        self.assertIn("root", err)

    def test_instalacao_limpa_protecao_sobrescrita_e_force(self):
        code, out, err = self._run()
        self.assertEqual(code, 0, err)
        self.assertIn("Proximos passos", out)

        master_keys = {}
        for tipo, port, dsn in (("DEV", "18000", "db_dev"), ("PROD", "18001", "db_prod")):
            root = os.path.join(self.dest_base, tipo, "script_scheduling_service")
            self.assertEqual(stat.S_IMODE(os.stat(root).st_mode), 0o750)
            self.assertTrue(os.path.isdir(os.path.join(root, "var", "shared", "carga_fiscal")))

            util_py = os.path.join(root, "scripts_ambiente", "utilitarios", "exemplo.py")
            util_txt = os.path.join(root, "scripts_ambiente", "utilitarios", "leia.txt")
            self.assertEqual(stat.S_IMODE(os.stat(util_py).st_mode), 0o555)
            self.assertEqual(stat.S_IMODE(os.stat(util_txt).st_mode), 0o444)

            common = os.path.join(root, "instance", "common.ini")
            self.assertEqual(stat.S_IMODE(os.stat(common).st_mode), 0o640)
            with open(common, encoding="utf-8") as f:
                common_txt = f.read()
            self.assertIn("dsn = %s" % dsn, common_txt)
            self.assertIn("driver_mode = cx_oracle", common_txt)
            self.assertIn("upload_max_size_mb = 15360", common_txt)

            env_sh = os.path.join(root, "instance", "env.sh")
            self.assertEqual(stat.S_IMODE(os.stat(env_sh).st_mode), 0o600)
            with open(env_sh, encoding="utf-8") as f:
                env_txt = f.read()
            self.assertIn('export SSS_LOCALE="en_US.utf8"', env_txt)
            self.assertIn('export SSS_IC_DIR="/opt/oracle/12c/lib"', env_txt)

            sec = os.path.join(root, "instance", "secrets.cfg")
            self.assertEqual(stat.S_IMODE(os.stat(sec).st_mode), 0o600)
            with open(sec, encoding="utf-8") as f:
                sec_txt = f.read()
            self.assertIn("password = CHANGE_ME", sec_txt)
            self.assertNotIn("cookie_key = CHANGE_ME", sec_txt)
            # [crypto] master_key nasce vazia: vale a chave padrão do código (decisão de
            # 17/12/2026), cujo valor não é copiado para o arquivo nem para a saída.
            self.assertTrue(re.search(r"(?m)^\[crypto\]$", sec_txt) is not None,
                            "secrets.cfg sem a seção [crypto] (%s)" % tipo)
            self.assertTrue(re.search(r"(?m)^master_key =$", sec_txt) is not None,
                            "secrets.cfg sem master_key vazia (%s)" % tipo)
            self.assertIn("DEFAULT_CRYPTO_MASTER_KEY", sec_txt)
            self.assertNotIn(sss_config.DEFAULT_CRYPTO_MASTER_KEY, sec_txt + out + err)
            master_keys[tipo] = sss_config.load_secrets(sec, role="agent").crypto_master_key
            self.assertIn("[environment:GFPREPROD]", sec_txt)
            self.assertIn("[environment:CLONE2]", sec_txt)
            for name in ("CLONE1", "CLONE6", "CLONE7"):
                self.assertIn("[environment:%s]" % name, sec_txt)

            web_cfg = os.path.join(root, "instance", "web0001", "config.ini")
            with open(web_cfg, encoding="utf-8") as f:
                self.assertIn("allowed_origins = http://127.0.0.1:%s" % port, f.read())

            ag_cfg = os.path.join(root, "instance", "agente0001", "config.ini")
            with open(ag_cfg, encoding="utf-8") as f:
                ag_txt = f.read()
            # Etapa 2 (D6): sem [agent] environments; o vinculo vem do banco.
            self.assertNotIn("environments", ag_txt)
            self.assertIn("max_parallel_jobs = 25", ag_txt)
            self.assertIn("PYTHONPATH", ag_txt)

            clone_cfg = os.path.join(root, "instance", "agente0002", "config.ini")
            with open(clone_cfg, encoding="utf-8") as f:
                clone_text = f.read()
            self.assertIn("[app]\nname = agente0002", clone_text)
            self.assertNotIn("environments", clone_text)
            self.assertIn("max_parallel_jobs = 25", clone_text)
            self.assertFalse(os.path.exists(os.path.join(root, "instance", "agente0003")))

        # Os dois tipos carregam a chave padrão do código.
        self.assertEqual(master_keys["DEV"], sss_config.DEFAULT_CRYPTO_MASTER_KEY)
        self.assertEqual(master_keys["PROD"], sss_config.DEFAULT_CRYPTO_MASTER_KEY)

        # Sem --force: recusa sobrescrever e preserva secrets.cfg intacto
        dev_sec = os.path.join(
            self.dest_base, "DEV", "script_scheduling_service", "instance", "secrets.cfg"
        )
        prod_marker = os.path.join(
            self.dest_base, "PROD", "script_scheduling_service", "instance", "marcador.txt"
        )
        with open(prod_marker, "w", encoding="utf-8") as f:
            f.write("manter\n")
        with open(dev_sec, encoding="utf-8") as f:
            before_sec = f.read()
        code, _out, err = self._run()
        self.assertEqual(code, 3)
        self.assertIn("sss-update.sh", err)
        with open(dev_sec, encoding="utf-8") as f:
            self.assertEqual(f.read(), before_sec)

        # --force --tipo DEV reinstala apenas DEV sem tocar em PROD
        code, _out, err = self._run("--tipo", "DEV", "--force")
        self.assertEqual(code, 0, err)
        self.assertTrue(os.path.exists(prod_marker))

    def test_recusa_pacote_adulterado(self):
        with open(os.path.join(self.pkg, "sss_vars.sh"), "a", encoding="utf-8") as f:
            f.write("# adulterado\n")
        code, _out, err = self._run()
        self.assertEqual(code, 2)
        self.assertIn("SHA256SUMS", err)
        self.assertFalse(os.path.exists(self.dest_base))

    def test_recusa_sss_agentes_no_formato_antigo(self):
        vars_path = os.path.join(self.pkg, "sss_vars.sh")
        with open(vars_path, encoding="utf-8") as f:
            text = f.read()
        old = 'SSS_AGENTES="agente0001 agente0002"'
        self.assertEqual(text.count(old), 1)
        with open(vars_path, "w", encoding="utf-8") as f:
            f.write(text.replace(old, 'SSS_AGENTES="agente0001:GFPREPROD agente0002"'))
        self._write_sums()
        code, _out, err = self._run()
        self.assertEqual(code, 2)
        self.assertIn("agente0001:GFPREPROD", err)
        self.assertIn("Agentes por Ambiente", err)
        self.assertFalse(os.path.exists(self.dest_base), "recusa antes de instalar")

    def test_sem_sss_agentes_usa_os_dois_agentes_padrao(self):
        vars_path = os.path.join(self.pkg, "sss_vars.sh")
        with open(vars_path, encoding="utf-8") as f:
            text = f.read()
        with open(vars_path, "w", encoding="utf-8") as f:
            f.write(text.replace('SSS_AGENTES="agente0001 agente0002"\n', ""))
        self._write_sums()
        code, _out, err = self._run("--tipo", "DEV")
        self.assertEqual(code, 0, err)
        instance = os.path.join(self.dest_base, "DEV", "script_scheduling_service", "instance")
        agents = sorted(n for n in os.listdir(instance) if n.startswith("agente"))
        self.assertEqual(agents, ["agente0001", "agente0002"])


if __name__ == "__main__":
    unittest.main()
