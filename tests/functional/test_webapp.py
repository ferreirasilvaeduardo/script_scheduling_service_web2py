# -*- coding: utf-8 -*-
"""Camada web da aplicacao (CR-021e): URL, registro e rotas expostas, hooks de seguranca e csrf_field.

As saidas esperadas do URL e do campo CSRF sao as do web2py, gravadas antes de o gluon sair do
repositorio (CR-021f1).
"""
import io
import logging
import os
import re
import sys
import types
import unittest
from html.parser import HTMLParser
from unittest import mock

from tests.support import _testenv  # noqa: F401 - ajusta sys.path (src/ e a raiz da aplicacao)

APP_DIR = _testenv.APP_DIR
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from sss.config import app_context  # noqa: E402
from sss.web.framework import HTTP, Context, Markup, Request, Response, Route, Session  # noqa: E402
from sss.web.framework.request import Args  # noqa: E402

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

    def test_param_records_actions_are_registered(self):
        controller = bootstrap.controllers(self._cfg())["admin_param_records"]
        self.assertEqual(set(bootstrap.actions(controller)),
                         {"index", "form", "save", "toggle", "delete"})

    def test_param_records_views_render(self):
        ctx = _context(controller="admin_param_records")
        context.bind(ctx)
        ctx.session.csrf_token = "token"
        ctx.response.env_label = "DEV"
        ctx.response.sss_menu = []
        ctx.response.sss_version = "test"
        ctx.response.sss_scripts = []
        ctx.response.flash = None
        data = {
            "result": {"items": [{"id": 1, "group_code": "A", "sort_order": 0,
                                  "active": "Y"}], "page": 1, "total": 1},
            "size": 20, "can_manage": True, "error": None,
            "active_filters": {}, "query_params": {},
        }
        html = bootstrap.render_view(ctx, "admin_param_records/index.html", data)
        self.assertIn("param-delete-1", html)
        form_data = {"param_record": {"id": None, "active": "Y"},
                     "val_fields": ("val_01",), "errors": {},
                     "general_error": None, "focus_field": None}
        html = bootstrap.render_view(ctx, "admin_param_records/form.html", form_data)
        self.assertIn('name="val_01"', html)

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


class AgentEnvsControllerTest(unittest.TestCase):
    """Tela Agentes por Ambiente (Etapa 2, 2b): rotas, views sem inline, fluxo de gravação."""

    def setUp(self):
        from sss.core import rbac  # pylint: disable=import-outside-toplevel
        from sss.core import security as core_sec  # pylint: disable=import-outside-toplevel
        from sss.persistence import repo_factory  # pylint: disable=import-outside-toplevel
        from sss.services import admin_agent_envs_service  # pylint: disable=import-outside-toplevel
        from sss.web.controllers import admin_agent_envs  # pylint: disable=import-outside-toplevel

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
        self.repo = repo_factory.get("agent_envs")
        self.controller = admin_agent_envs
        svc = admin_agent_envs_service.AdminAgentEnvsService(
            self.repo, repo_factory.get("catalog"), repo_factory.get("agents"), LOG)
        self.ctx = rbac.user_context({
            "user_id": 1, "login": "admin", "profile_id": 1, "active_user": "Y",
            "active_profile": "Y", "is_admin": "N", "perm_version": 1,
            "features": ["MANAGE_AGENT_ENVS"], "environments": [], "scripts": []})
        patcher = mock.patch.object(admin_agent_envs, "_require_func", return_value=self.ctx)
        patcher.start()
        self.addCleanup(patcher.stop)
        p_svc = mock.patch.object(admin_agent_envs.service, "_service", return_value=svc)
        p_svc.start()
        self.addCleanup(p_svc.stop)
        previous = app_context.get_config()
        self.addCleanup(app_context.set_config, previous)
        app_context.set_config(types.SimpleNamespace(
            app=types.SimpleNamespace(name="web0001"),
            web=types.SimpleNamespace(trusted_proxies=())))

    @staticmethod
    def _bind(function, method="GET", args=(), post=None):
        ctx = _context(controller="admin_agent_envs", function=function, method=method)
        ctx.request.args = Args(list(args))
        ctx.session.csrf_token = "token"
        ctx.response.env_label = "DEV"
        ctx.response.sss_menu = []
        ctx.response.sss_version = "test"
        ctx.response.sss_scripts = []
        ctx.response.flash = None
        if post:
            ctx.request.post_vars.update(post)
        context.bind(ctx)
        return ctx

    def _assert_no_inline(self, html):
        lowered = html.lower()
        self.assertNotIn("style=", lowered)
        self.assertIsNone(re.search(r"<script(?![^>]*\bsrc=)", lowered), "só script externo")
        for event in (" onclick=", " onchange=", " onsubmit=", " onload="):
            self.assertNotIn(event, lowered)

    def test_actions_registered(self):
        registry = bootstrap.controllers(types.SimpleNamespace(
            app=types.SimpleNamespace(name="web0001")))
        self.assertEqual(set(bootstrap.actions(registry["admin_agent_envs"])),
                         {"index", "form", "save"})

    def test_index_e_form_renderizam_sem_inline(self):
        ctx = self._bind("index")
        data = self.controller.index()
        html = bootstrap.render_view(ctx, "admin_agent_envs/index.html", data)
        self.assertIn("agente-host01 (Ativo)", html)
        self.assertIn("/admin_agent_envs/form/1", html)
        self._assert_no_inline(html)
        ctx = self._bind("form", args=["2"])
        data = self.controller.form()
        html = bootstrap.render_view(ctx, ctx.response.view, data)
        self.assertIn('list="agent-suggestions"', html)
        self.assertIn('<option value="agente-host01"></option>', html)
        self.assertIn('value="agente-host02" checked', html)
        self.assertIn('name="_csrf"', html)
        self._assert_no_inline(html)

    def test_form_de_ambiente_inexistente_e_404(self):
        self._bind("form", args=["999"])
        with self.assertRaises(HTTP) as raised:
            self.controller.form()
        self.assertEqual(raised.exception.status, 404)

    def test_save_so_por_post(self):
        self._bind("save", method="GET")
        with self.assertRaises(HTTP) as raised:
            self.controller.save()
        self.assertEqual(raised.exception.status, 405)

    def test_save_grava_e_redireciona(self):
        version = self.controller.service.form(self.ctx, 1)["version"]
        ctx = self._bind("save", method="POST", post={
            "id": "1", "version": version, "agents": "agente-host01",
            "new_agents": "agente0007"})
        with self.assertRaises(HTTP) as raised:
            self.controller.save()
        self.assertEqual(raised.exception.status, 303)
        self.assertEqual(self.repo.get(1), ["agente-host01", "agente0007"])
        self.assertEqual(ctx.session.flash["kind"], "success")

    def test_save_com_erro_mantem_o_que_foi_enviado(self):
        version = self.controller.service.form(self.ctx, 2)["version"]
        ctx = self._bind("save", method="POST", post={
            "id": "2", "version": version, "agents": [], "new_agents": "Agente-X"})
        page = self.controller.save()
        self.assertIn("new_agents", page["errors"])
        self.assertEqual(page["environment"]["marked"], [])
        self.assertEqual(page["environment"]["new_agents"], "Agente-X")
        self.assertEqual(self.repo.get(2), ["agente-host02"])
        html = bootstrap.render_view(ctx, ctx.response.view, page)
        self.assertNotIn('value="agente-host02" checked', html)
        self.assertIn('aria-invalid="true"', html)


class SettingsControllerTest(unittest.TestCase):
    """Tela Configurações (CR-040, C4): rotas, views sem inline, gravar e voltar ao padrão."""

    def setUp(self):
        from sss.core import rbac  # pylint: disable=import-outside-toplevel
        from sss.core import security as core_sec  # pylint: disable=import-outside-toplevel
        from sss.persistence import repo_factory  # pylint: disable=import-outside-toplevel
        from sss.services import admin_settings_service  # pylint: disable=import-outside-toplevel
        from sss.web.controllers import admin_settings  # pylint: disable=import-outside-toplevel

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
        self.repo = repo_factory.get("settings")
        self.store = repo_factory._fake_store  # pylint: disable=protected-access
        self.controller = admin_settings
        self.svc = admin_settings_service.AdminSettingsService(
            self.repo, repo_factory.get("agents"), repo_factory.get("agent_envs"), LOG)
        self.ctx = rbac.user_context({
            "user_id": 1, "login": "admin", "profile_id": 1, "active_user": "Y",
            "active_profile": "Y", "is_admin": "N", "perm_version": 1,
            "features": ["MANAGE_SETTINGS"], "environments": [], "scripts": []})
        p_func = mock.patch.object(admin_settings, "_require_func", return_value=self.ctx)
        p_func.start()
        self.addCleanup(p_func.stop)
        p_svc = mock.patch.object(admin_settings.service, "_service", return_value=self.svc)
        p_svc.start()
        self.addCleanup(p_svc.stop)
        previous = app_context.get_config()
        self.addCleanup(app_context.set_config, previous)
        app_context.set_config(types.SimpleNamespace(
            app=types.SimpleNamespace(name="web0001"),
            storage=types.SimpleNamespace(shared_base_dir="/srv/shared", output_base_dir="/srv/out",
                                          log_base_dir="/srv/logs", script_base_dir="/srv/scr"),
            oracle=types.SimpleNamespace(user="sss_web", dsn="db:1521/svc", owner="openrisow",
                                         table_prefix="tbsdev_", driver_mode="auto"),
            web=types.SimpleNamespace(trusted_proxies=(), allowed_origins=("https://sss:8443",))))

    @staticmethod
    def _bind(function, method="GET", args=(), post=None, get=None):
        ctx = _context(controller="admin_settings", function=function, method=method)
        ctx.request.args = Args(list(args))
        ctx.session.csrf_token = "token"
        ctx.response.env_label = "DEV"
        ctx.response.sss_menu = []
        ctx.response.sss_version = "test"
        ctx.response.sss_scripts = []
        ctx.response.flash = None
        if post:
            ctx.request.post_vars.update(post)
        if get:
            ctx.request.get_vars.update(get)
        context.bind(ctx)
        return ctx

    def _assert_no_inline(self, html):
        lowered = html.lower()
        self.assertNotIn("style=", lowered)
        self.assertIsNone(re.search(r"<script(?![^>]*\bsrc=)", lowered), "só script externo")
        for event in (" onclick=", " onchange=", " onsubmit=", " onload="):
            self.assertNotIn(event, lowered)

    def _version(self, scope, key):
        return self.svc.form(self.ctx, scope, key)["version"]

    def _audits(self):
        return [a for a in self.store.audit.values() if a["action"] == "SETTINGS_UPDATE"]

    def test_actions_registered(self):
        registry = bootstrap.controllers(types.SimpleNamespace(
            app=types.SimpleNamespace(name="web0001")))
        self.assertEqual(set(bootstrap.actions(registry["admin_settings"])),
                         {"index", "form", "save", "reset"})

    def test_index_mostra_todos_os_parametros_com_o_padrao(self):
        ctx = self._bind("index")
        data = self.controller.index()
        html = bootstrap.render_view(ctx, "admin_settings/index.html", data)
        self.assertIn(u"Um parâmetro que não for configurado segue o valor padrão do sistema", html)
        self.assertIn(u"Global (todos os processos)", html)
        self.assertIn(u"Nó web web0001", html)
        self.assertIn(u"Não configurado: segue o padrão do sistema (RUN_ONCE)", html)
        for key in ("misfire_policy", "login_lockout_s", "trusted_proxies"):
            self.assertIn("/admin_settings/form/GLOBAL/%s" % key if key != "trusted_proxies"
                          else "/admin_settings/form/web0001/trusted_proxies", html)
        # Quadro "Arquivos": caminhos, banco sem senha e origens do nó atual.
        self.assertIn("/srv/shared", html)
        self.assertIn("openrisow", html)
        self.assertIn("https://sss:8443", html)
        self.assertNotIn("password", html.lower())
        self._assert_no_inline(html)

    def test_index_com_outro_codigo(self):
        ctx = self._bind("index", get={"scope": "agente0777"})
        data = self.controller.index()
        html = bootstrap.render_view(ctx, "admin_settings/index.html", data)
        self.assertIn("Agente agente0777", html)
        self.assertIn("/admin_settings/form/agente0777/max_parallel_jobs", html)
        ctx = self._bind("index", get={"scope": "Outro!"})
        data = self.controller.index()
        self.assertTrue(data["scope_error"])
        html = bootstrap.render_view(ctx, "admin_settings/index.html", data)
        self.assertIn('aria-invalid="true"', html)
        self.assertNotIn("Outro!</h2>", html)

    def test_form_renderiza_sem_inline(self):
        ctx = self._bind("form", args=["GLOBAL", "log_level"])
        data = self.controller.form()
        html = bootstrap.render_view(ctx, ctx.response.view, data)
        self.assertIn('<option value="INFO">INFO (padrão)</option>', html)
        self.assertIn('name="_csrf"', html)
        self.assertNotIn("/admin_settings/reset", html, "sem linha, sem Voltar ao padrão")
        self._assert_no_inline(html)
        ctx = self._bind("form", args=["agente0001", "python_isolated"])
        data = self.controller.form()
        html = bootstrap.render_view(ctx, ctx.response.view, data)
        self.assertIn('<option value="false">false (padrão)</option>', html)

    def test_form_de_parametro_inexistente_e_404(self):
        for args in (["GLOBAL", "nao_existe"], ["GLOBAL", "max_parallel_jobs"], ["x", "log_level"],
                     ["GLOBAL"], []):
            self._bind("form", args=args)
            with self.assertRaises(HTTP) as raised:
                self.controller.form()
            self.assertEqual(raised.exception.status, 404, args)

    def test_sem_funcionalidade_e_403(self):
        from sss.core import rbac  # pylint: disable=import-outside-toplevel
        no_feature = rbac.user_context({
            "user_id": 2, "login": "op", "profile_id": 2, "active_user": "Y",
            "active_profile": "Y", "is_admin": "N", "perm_version": 1,
            "features": ["VIEW_AUDIT"], "environments": [], "scripts": []})
        with mock.patch.object(self.controller, "_require_func", return_value=no_feature):
            for function, method, args in (("index", "GET", ()),
                                           ("form", "GET", ("GLOBAL", "log_level")),
                                           ("save", "POST", ()), ("reset", "POST", ())):
                self._bind(function, method=method, args=args,
                           post={"scope": "GLOBAL", "key": "log_level", "value": "DEBUG"})
                with self.assertRaises(HTTP) as raised:
                    getattr(self.controller, function)()
                self.assertEqual(raised.exception.status, 403, function)
        self.assertEqual(self.repo.list(), [])

    def test_save_e_reset_so_por_post(self):
        for function in ("save", "reset"):
            self._bind(function, method="GET")
            with self.assertRaises(HTTP) as raised:
                getattr(self.controller, function)()
            self.assertEqual(raised.exception.status, 405)

    def test_save_grava_audita_e_reset_volta_ao_padrao(self):
        ctx = self._bind("save", method="POST", post={
            "scope": "agente0001", "key": "max_parallel_jobs", "value": " 4 ",
            "version": self._version("agente0001", "max_parallel_jobs")})
        with self.assertRaises(HTTP) as raised:
            self.controller.save()
        self.assertEqual(raised.exception.status, 303)
        self.assertEqual(ctx.session.flash["kind"], "success")
        self.assertEqual([(r["scope"], r["setting_key"], r["setting_value"])
                          for r in self.repo.list()], [("agente0001", "max_parallel_jobs", "4")])
        ctx = self._bind("form", args=["agente0001", "max_parallel_jobs"])
        data = self.controller.form()
        html = bootstrap.render_view(ctx, ctx.response.view, data)
        self.assertIn("/admin_settings/reset", html)
        self.assertIn(u"Voltar ao padrão (8)", html)
        self._assert_no_inline(html)
        ctx = self._bind("reset", method="POST", post={
            "scope": "agente0001", "key": "max_parallel_jobs",
            "version": self._version("agente0001", "max_parallel_jobs")})
        with self.assertRaises(HTTP) as raised:
            self.controller.reset()
        self.assertEqual(raised.exception.status, 303)
        self.assertEqual(self.repo.list(), [])
        self.assertEqual([a["detail"] for a in self._audits()],
                         ["agente0001 max_parallel_jobs: padrao (8) -> 4",
                          "agente0001 max_parallel_jobs: 4 -> padrao (8)"])

    def test_save_mesmo_valor_avisa_sem_gravar(self):
        self._bind("save", method="POST", post={
            "scope": "GLOBAL", "key": "log_level", "value": "DEBUG",
            "version": self._version("GLOBAL", "log_level")})
        with self.assertRaises(HTTP):
            self.controller.save()
        ctx = self._bind("save", method="POST", post={
            "scope": "GLOBAL", "key": "log_level", "value": "DEBUG",
            "version": self._version("GLOBAL", "log_level")})
        with self.assertRaises(HTTP):
            self.controller.save()
        self.assertEqual(ctx.session.flash["kind"], "warning")
        self.assertEqual(len(self._audits()), 1)

    def test_save_fora_da_faixa_mantem_o_digitado(self):
        ctx = self._bind("save", method="POST", post={
            "scope": "GLOBAL", "key": "script_timeout_s", "value": "0",
            "version": self._version("GLOBAL", "script_timeout_s")})
        page = self.controller.save()
        self.assertIn("value", page["errors"])
        self.assertEqual(page["setting"]["submitted_value"], "0")
        html = bootstrap.render_view(ctx, ctx.response.view, page)
        self.assertIn('aria-invalid="true"', html)
        self.assertIn('value="0"', html)
        self.assertEqual(self.repo.list(), [])
        self.assertEqual(self._audits(), [])

    def test_save_com_versao_antiga_e_conflito(self):
        old = self._version("GLOBAL", "login_lockout_s")
        self.svc.save(self.ctx, "10.0.0.1", "GLOBAL", "login_lockout_s",
                      {"value": "600", "version": old})
        ctx = self._bind("save", method="POST", post={
            "scope": "GLOBAL", "key": "login_lockout_s", "value": "300", "version": old})
        page = self.controller.save()
        self.assertTrue(page["general_error"])
        self.assertEqual(ctx.response.flash["kind"], "error")
        self.assertEqual([r["setting_value"] for r in self.repo.list()], ["600"])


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
                "name": "Job Lote", "description": "d", "script_group": "OPERACIONAL",
                "category": "SCRIPTS", "stage": "EXECUCAO", "interpreter": "python3",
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


class DefaultMasterKeyWarningTest(unittest.TestCase):
    """Subida do web com a chave mestra padrao (decisao de 17/12/2026, README §4.1)."""

    def test_warns_only_for_default_key_and_never_logs_it(self):
        from sss.config import sss_config  # pylint: disable=import-outside-toplevel
        default = sss_config.DEFAULT_CRYPTO_MASTER_KEY
        log = logging.getLogger("sss_web_default_key_test")
        with self.assertLogs(log, "WARNING") as logs:
            self.assertTrue(bootstrap.warn_default_master_key(
                sss_config.Secrets(None, None, {}, crypto_master_key=default,
                                   crypto_master_key_is_default=True), log))
        self.assertIn(sss_config.MSG_DEFAULT_CRYPTO_MASTER_KEY, logs.output[0])
        self.assertNotIn(default, "".join(logs.output))
        own = sss_config.Secrets(None, None, {}, crypto_master_key="k" * 32)
        with mock.patch.object(log, "warning") as warning:
            self.assertFalse(bootstrap.warn_default_master_key(own, log))
        warning.assert_not_called()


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


class CatalogTreeAndTicketsSortViewsTest(unittest.TestCase):
    """Renderizacao real de admin_scripts/form, tickets/catalog (arvore) e tickets/index (sort)."""

    def setUp(self):
        import datetime  # pylint: disable=import-outside-toplevel
        from sss.core import rbac  # pylint: disable=import-outside-toplevel
        from sss.core import security as core_sec  # pylint: disable=import-outside-toplevel
        from sss.persistence import repo_factory  # pylint: disable=import-outside-toplevel
        from sss.services import ticket_service  # pylint: disable=import-outside-toplevel
        from sss.ui import ui_helpers  # pylint: disable=import-outside-toplevel
        from sss.web.framework.template import Templates  # pylint: disable=import-outside-toplevel

        self.datetime = datetime
        self.ui_helpers = ui_helpers
        self.templates = Templates(os.path.join(_testenv.WEB_DIR, "templates"))
        p_iter = mock.patch.object(core_sec, "ITERATIONS", 1000)
        p_iter.start()
        self.addCleanup(p_iter.stop)
        p_pwd = mock.patch.dict(os.environ, {repo_factory.ENV_DEV_PASSWORD: "senha-dev-teste-123"})
        p_pwd.start()
        self.addCleanup(p_pwd.stop)
        repo_factory.configure({"app": {"data_backend": "FAKE"}})
        repo_factory.reset_singletons()
        self.addCleanup(repo_factory.reset_singletons)
        self.addCleanup(repo_factory.configure, None)

        self.svc = ticket_service.TicketService(
            repo_factory.get("catalog"), repo_factory.get("tickets"), LOG
        )
        self.admin_ctx = rbac.user_context({
            "user_id": 1, "login": "admin", "profile_id": 1,
            "active_user": "Y", "active_profile": "Y", "is_admin": "Y",
            "perm_version": 1,
            "features": ["EXEC_SCRIPT", "VIEW_LOGS", "MANAGE_SCHEDULES", "MANAGE_SCRIPTS"],
            "environments": ["PRODUCAO", "HOMOLOGACAO"],
            "scripts": [1, 2, 3, 4, 6],
        })
        self.op_ctx = rbac.user_context({
            "user_id": 2, "login": "op.prod", "profile_id": 2,
            "active_user": "Y", "active_profile": "Y", "is_admin": "N",
            "perm_version": 1,
            "features": ["EXEC_SCRIPT", "VIEW_LOGS"],
            "environments": ["PRODUCAO"],
            "scripts": [1, 6],
        })

    def _render(self, view, **ctx_vars):
        ctx = _context()
        ctx.response.sss_menu = []
        ctx.response.sss_scripts = []
        context.bind(ctx)
        ctx.session.csrf_token = "tok"
        base = {
            "URL": context.URL,
            "session": ctx.session,
            "request": ctx.request,
            "response": ctx.response,
            "csrf_field": security.csrf_field,
            "sss_ctx": self.admin_ctx,
            "ui_helpers": self.ui_helpers,
        }
        base.update(ctx_vars)
        return self.templates.render(view, base)

    def test_admin_scripts_form_exige_grupo_categoria_etapa_50_chars(self):
        from sss.services import admin_scripts_service  # pylint: disable=import-outside-toplevel
        scr = {
            "id": None, "name": "", "description": "", "script_group": "",
            "category": "", "stage": "", "interpreter": "python3",
            "path_file": "", "param_type": "NAMED", "max_parallel_env": 1,
            "timeout_s": "", "active": "Y", "version": "", "active_schedules": 0,
            "validation_note": admin_scripts_service.VALIDATION_NOTE,
            "profiles_selection": [], "environments_selection": [],
            "parameters_links": [], "parameters_available": [], "parameters_version": "",
        }
        html = self._render(
            "admin_scripts/form.html",
            scr=scr, errors={}, general_error=None, focus_field=None,
            interpreters=admin_scripts_service.INTERPRETER_LABELS,
            param_types=admin_scripts_service.PARAM_TYPE_LABELS,
            deactivation_warning=admin_scripts_service.DEACTIVATION_WARNING,
            can_manage_script_files=False,
        )
        for field in ("script_group", "category", "stage"):
            self.assertIn('id="field-%s"' % field, html)
            self.assertIn('name="%s"' % field, html)
            self.assertIn('maxlength="50"', html)
            self.assertIn('required', html)

    def test_admin_scripts_ordem_de_exibicao_no_form_e_na_lista(self):
        """CR-041: campo Ordem de exibicao no formulario (com erro) e coluna Ordem na lista."""
        from sss.services import admin_scripts_service  # pylint: disable=import-outside-toplevel
        scr = {
            "id": None, "name": "", "description": "", "script_group": "",
            "category": "", "stage": "", "interpreter": "python3",
            "path_file": "", "param_type": "NAMED", "max_parallel_env": 1,
            "timeout_s": "", "sort_order": "100000", "active": "Y", "version": "", "active_schedules": 0,
            "validation_note": admin_scripts_service.VALIDATION_NOTE,
            "profiles_selection": [], "environments_selection": [],
            "parameters_links": [], "parameters_available": [], "parameters_version": "",
        }
        html = self._render(
            "admin_scripts/form.html",
            scr=scr, errors={"sort_order": admin_scripts_service.MSG_SORT_ORDER}, general_error=None,
            focus_field="sort_order", interpreters=admin_scripts_service.INTERPRETER_LABELS,
            param_types=admin_scripts_service.PARAM_TYPE_LABELS,
            deactivation_warning=admin_scripts_service.DEACTIVATION_WARNING,
            can_manage_script_files=False,
        )
        self.assertIn('id="field-sort_order"', html)
        self.assertIn('name="sort_order"', html)
        self.assertIn(u"Ordem de exibição", html)
        self.assertIn(u"em branco vale 100", html)
        self.assertIn(u"Informe um número de 0 a 99999", html)
        item = {"id": 7, "name": "carga", "sort_order": 30, "script_group": "G", "category": "C",
                "interpreter": "python3", "path_file": "carga.py", "homologated_environments": [],
                "profile_names": [], "param_type": "NAMED", "param_names": [], "active": "Y"}
        html = self._render(
            "admin_scripts/index.html",
            result={"items": [item], "total": 1, "page": 1, "size": 20}, error=None, active_filters={},
            size=20, interpreters=admin_scripts_service.INTERPRETER_LABELS, query_params={"size": 20},
            can_manage_script_files=False,
        )
        self.assertIn(">Código<", html)
        self.assertIn(">7<", html)
        self.assertIn(">Ordem<", html)
        self.assertIn(">30<", html)
        self.assertNotIn("style=", html)

    def test_admin_scripts_codigo_e_diretorio_entrada_no_form_inclusao_e_edicao(self):
        """Exibe aviso na inclusao e codigo/script_<id> na edicao, sem style= inline."""
        from sss.services import admin_scripts_service  # pylint: disable=import-outside-toplevel
        base = {
            "name": "carga", "description": "", "script_group": "G", "category": "C",
            "stage": "E", "interpreter": "python3", "path_file": "carga.py",
            "param_type": "NAMED", "max_parallel_env": 1, "timeout_s": "",
            "sort_order": 100, "active": "Y", "version": "v1", "active_schedules": 0,
            "validation_note": admin_scripts_service.VALIDATION_NOTE,
            "profiles_selection": [], "environments_selection": [],
            "parameters_links": [], "parameters_available": [], "parameters_version": "",
        }
        common_ctx = dict(
            errors={}, general_error=None, focus_field=None,
            interpreters=admin_scripts_service.INTERPRETER_LABELS,
            param_types=admin_scripts_service.PARAM_TYPE_LABELS,
            deactivation_warning=admin_scripts_service.DEACTIVATION_WARNING,
            can_manage_script_files=False,
        )
        html_new = self._render(
            "admin_scripts/form.html",
            scr=dict(base, id=None, input_dir_name=None, input_dir_path=None),
            **common_ctx
        )
        self.assertIn(u"serão gerados automaticamente ao salvar", html_new)
        self.assertIn("script_&lt;id&gt;", html_new)
        self.assertNotIn("style=", html_new)

        html_edit = self._render(
            "admin_scripts/form.html",
            scr=dict(base, id=42, input_dir_name="script_42", input_dir_path="/srv/inputs/script_42"),
            **common_ctx
        )
        self.assertIn("#42", html_edit)
        self.assertIn(u"Código do script", html_edit)
        self.assertIn("script_42", html_edit)
        self.assertIn("/srv/inputs/script_42", html_edit)
        self.assertNotIn("style=", html_edit)

    def test_tickets_catalog_renderiza_arvore_recolhida_e_controller_anexa_js(self):
        from sss.services import ticket_service  # pylint: disable=import-outside-toplevel
        from sss.web.controllers import tickets  # pylint: disable=import-outside-toplevel

        ctx_web = _context(controller="tickets", function="catalog", method="GET")
        context.bind(ctx_web)
        with mock.patch.object(tickets, "_require_func", return_value=self.op_ctx), \
                mock.patch.object(tickets.ticket_service, "_service", return_value=self.svc):
            page = tickets.catalog()
        self.assertIn("js/app/catalog.js", ctx_web.response.sss_scripts)

        html = self._render(
            "tickets/catalog.html",
            tree=page["tree"], error=None, can_schedule=page["can_schedule"],
            status_filters=page["status_filters"], sss_ctx=self.op_ctx,
        )
        self.assertIn('data-component="catalogTree"', html)
        self.assertIn('id="filter-routine-status"', html)
        self.assertIn('data-action="expandAll"', html)
        self.assertIn('data-action="collapseAll"', html)
        self.assertIn('class="sss-tree-body" data-tree-body hidden', html)
        self.assertIn("em CARGAS", html)
        self.assertIn("carga_diaria", html)
        # op.prod enxerga CARGAS e FISCAL, nao MANUTENCAO nem INTEGRACAO fora de seu perfil.
        self.assertNotIn("cleanup_tmp", html)
        self.assertNotIn("sync_tabelas", html)
        self.assertIn(ticket_service.CATALOG_STATUS_FILTERS[1][1], html)

    def test_tickets_index_renderiza_cabecalhos_ordenaveis_e_aviso_multipagina(self):
        items = [
            {
                "id": 10, "script_name": "carga_diaria", "environment": "PRODUCAO",
                "status": "FAILED", "status_label": u"Deu erro",
                "status_reason": "EXIT_ERROR", "reason_description": "Erro",
                "reason_name": u"Erro no script", "cancel_requested": False,
                "priority": 1, "requested_by": "outra pessoa", "source": "manual",
                "created_at": self.datetime.datetime(2026, 12, 15, 10, 0, 0),
                "scheduled_at": None, "scheduled_future": None,
                "started_at": self.datetime.datetime(2026, 12, 15, 10, 1, 0),
                "duration": "12 s", "duration_s": 12,
            },
            {
                "id": 11, "script_name": "validacao_fiscal", "environment": "PRODUCAO",
                "status": "PENDING", "status_label": u"Esperando",
                "status_reason": None, "reason_description": None,
                "reason_name": None, "cancel_requested": False,
                "priority": 2, "requested_by": "op.prod", "source": "agendamento",
                "created_at": self.datetime.datetime(2026, 12, 15, 11, 0, 0),
                "scheduled_at": None, "scheduled_future": None,
                "started_at": None, "duration": "-", "duration_s": None,
            },
        ]
        result_multi = {"items": items, "total": 45, "page": 1, "size": 20, "total_capped": False}
        html_multi = self._render(
            "tickets/index.html",
            result=result_multi, error=None, page=1, size=20, query_params={"size": 20},
            fragment_url="/tickets/index.load", active_filters={},
            options={"status": ("PENDING", "FAILED"), "environments": ["PRODUCAO"],
                     "scripts": [(1, "carga_diaria")], "sources": (("manual", "Manual"),)},
            can_filter_requester=True,
        )
        self.assertIn('data-multi-page="1"', html_multi)
        self.assertIn('data-sort-page-notice role="note" hidden', html_multi)
        self.assertIn('data-action="resetSort" hidden', html_multi)
        self.assertEqual(html_multi.count('aria-sort="none"'), 9)
        self.assertIn('data-sort-value="12"', html_multi)
        self.assertIn('data-sort-value="2026-12-15T10:00:00"', html_multi)
        self.assertIn('data-default-order="0"', html_multi)
        self.assertIn('data-default-order="1"', html_multi)
        self.assertIn("outra pessoa", html_multi)

        html_single = self._render(
            "tickets/index.load",
            result={"items": items, "total": 2, "page": 1, "size": 20, "total_capped": False},
            error=None, page=1, size=20, query_params={"size": 20},
        )
        self.assertIn('data-multi-page="0"', html_single)


class _HtmlAudit(HTMLParser):
    """Tags e atributos do HTML renderizado (para conferir que nada sai inline)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.scripts_inline = 0
        self.attributes = []

    def handle_starttag(self, tag, attrs):
        names = [name for name, _value in attrs]
        if tag == "script" and "src" not in names:
            self.scripts_inline += 1
        self.attributes.extend((tag, name, value) for name, value in attrs)


class _DocsControllerBase(unittest.TestCase):
    """Preparo comum dos testes do controller docs (CR-043 e CR-044), sem testes próprios."""

    def setUp(self):
        from sss.core import rbac  # pylint: disable=import-outside-toplevel
        from sss.services import docs_service  # pylint: disable=import-outside-toplevel
        from sss.web.controllers import docs  # pylint: disable=import-outside-toplevel

        self.rbac = rbac
        self.docs = docs
        self.docs_service = docs_service
        previous = app_context.get_config()
        self.addCleanup(app_context.set_config, previous)
        app_context.set_config(types.SimpleNamespace(
            app=types.SimpleNamespace(name="web0001"),
            web=types.SimpleNamespace(trusted_proxies=(), allowed_origins=("https://sss",))))
        p_log = mock.patch.object(security, "log", return_value=LOG)
        p_log.start()
        self.addCleanup(p_log.stop)
        p_wlog = mock.patch.object(docs, "_log", LOG)
        p_wlog.start()
        self.addCleanup(p_wlog.stop)
        self.svc = docs_service.DocsService(APP_DIR, LOG)
        p_svc = mock.patch.object(docs_service, "_service", side_effect=lambda: self.svc)
        p_svc.start()
        self.addCleanup(p_svc.stop)
        self.user = self._user([])
        p_login = mock.patch.object(docs, "_require_login", side_effect=lambda: self.user)
        p_login.start()
        self.addCleanup(p_login.stop)

    def _user(self, features, is_admin="N"):
        return self.rbac.user_context({
            "user_id": 3, "login": "consulta", "profile_id": 3, "active_user": "Y",
            "active_profile": "Y", "is_admin": is_admin, "perm_version": 1,
            "features": features, "environments": [], "scripts": []})

    def _bind(self, function, method="GET"):
        from sss.ui import ui_menu  # pylint: disable=import-outside-toplevel
        ctx = _context(controller="docs", function=function, method=method)
        ctx.session.csrf_token = "token"
        ctx.response.env_label = "DEV"
        ctx.response.sss_version = "test"
        ctx.response.sss_scripts = []
        ctx.response.flash = None
        context.bind(ctx)
        context.set_user(self.user)
        ctx.response.sss_menu = ui_menu.build_menu(self.user["features"], self.user["is_admin"],
                                                   ("docs", function))
        return ctx

    def _render(self, function):
        ctx = self._bind(function)
        data = getattr(self.docs, function)()
        self.assertIsInstance(data["body"], Markup)
        return ctx, bootstrap.render_view(ctx, "docs/view.html", data)

    def _assert_no_inline(self, html):
        audit = _HtmlAudit()
        audit.feed(html)
        self.assertEqual(audit.scripts_inline, 0)
        for tag, name, value in audit.attributes:
            self.assertNotEqual(name, "style", tag)
            self.assertFalse(name.startswith("on"), "%s %s" % (tag, name))
            if name == "href":
                self.assertFalse(value.lower().startswith(("javascript:", "data:", "http:", "https:")),
                                 value)


class DocsControllerTest(_DocsControllerBase):
    """Documentos em HTML (CR-043): rotas, RBAC, 404/405, HTML sem inline, cabeçalhos e menu."""

    def test_actions_registered(self):
        registry = bootstrap.controllers(types.SimpleNamespace(app=types.SimpleNamespace(name="web0001")))
        self.assertEqual(set(bootstrap.actions(registry["docs"])),
                         {"manual", "readme", "agents", "image"})

    def test_manual_para_todo_autenticado_sem_inline(self):
        _ctx, html = self._render("manual")
        self._assert_no_inline(html)
        self.assertIn(u"<h1 class=\"sss-page-title\">Manual do usuário</h1>", html)
        self.assertIn(u"Última alteração do arquivo:", html)
        self.assertIn('<nav class="sss-card sss-doc-toc"', html)
        self.assertIn('<article class="sss-card sss-doc">', html)
        self.assertNotIn('class="sss-doc-bar"', html, "só o manual: sem barra")
        self.assertIn('href="/script_scheduling_service/docs/manual" aria-current="page"', html,
                      "menu AJUDA com o manual ativo")
        self.assertNotIn("/script_scheduling_service/docs/readme", html)

    def test_tecnicos_sem_view_tech_docs_dao_403(self):
        for function in ("readme", "agents"):
            with self.subTest(function=function):
                self._bind(function)
                with mock.patch.object(self.docs, "_log") as log, self.assertRaises(HTTP) as raised:
                    getattr(self.docs, function)()
                self.assertEqual(raised.exception.status, 403)
                self.assertIn("VIEW_TECH_DOCS", log.warning.call_args[0])

    def test_tecnicos_com_view_tech_docs(self):
        self.user = self._user(["VIEW_TECH_DOCS"])
        for function in ("readme", "agents"):
            with self.subTest(function=function):
                _ctx, html = self._render(function)
                self._assert_no_inline(html)
                self.assertIn('class="sss-doc-bar"', html)
                self.assertIn('class="btn btn-sm btn-primary" href="/script_scheduling_service/docs/%s" '
                              'aria-current="page"' % function, html)
                for key in ("manual", "readme", "agents"):
                    self.assertIn('href="/script_scheduling_service/docs/%s"' % key, html)
                self.assertIn("Documentação técnica", html, "item do menu AJUDA")

    def test_administrador_le_tudo(self):
        self.user = self._user([], is_admin="Y")
        for function in ("manual", "readme", "agents"):
            with self.subTest(function=function):
                self._render(function)

    def test_metodo_diferente_de_get_e_head_da_405(self):
        for method in ("POST", "PUT", "DELETE"):
            with self.subTest(method=method):
                self._bind("manual", method=method)
                with self.assertRaises(HTTP) as raised:
                    self.docs.manual()
                self.assertEqual(raised.exception.status, 405)
        self._bind("manual", method="HEAD")
        self.assertIn("body", self.docs.manual())

    def test_arquivo_recusado_da_404(self):
        import tempfile  # pylint: disable=import-outside-toplevel
        with tempfile.TemporaryDirectory() as empty:
            self.svc = self.docs_service.DocsService(empty, LOG)
            self._bind("manual")
            with self.assertRaises(HTTP) as raised:
                self.docs.manual()
        self.assertEqual(raised.exception.status, 404)

    def test_cabecalhos_de_seguranca_e_no_store(self):
        ctx, _html = self._render("manual")
        security.after_request(ctx)
        for name, value in security.SECURITY_HEADERS.items():
            self.assertEqual(ctx.response.headers[name], value)
        self.assertEqual(ctx.response.headers["Cache-Control"], "no-store")
        self.assertIn("script-src 'self'", ctx.response.headers["Content-Security-Policy"])

    def test_resolver_publica_as_tres_rotas(self):
        with mock.patch.object(bootstrap, "DEV_CONTROLLER", os.path.join(APP_DIR, "nao_existe.py")):
            resolve = bootstrap.make_resolver(bootstrap.controllers(
                types.SimpleNamespace(app=types.SimpleNamespace(name="web0001"))))
        for function in ("manual", "readme", "agents", "image"):
            self.assertTrue(callable(resolve(Route("docs", function, "html", []))))
        for function in ("project_context", "_page", "index", "view"):
            self.assertIsNone(resolve(Route("docs", function, "html", [])), function)


class DocsImageControllerTest(_DocsControllerBase):
    """Imagens do manual (CR-044, §4): fluxo do disco, cabeçalhos, cache privado, 403/404/405."""

    def setUp(self):
        import shutil  # pylint: disable=import-outside-toplevel
        import tempfile  # pylint: disable=import-outside-toplevel
        super().setUp()
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        os.makedirs(os.path.join(self.root, "docs", "manual", "img"))
        with open(os.path.join(self.root, "docs", "manual", "MANUAL_DO_USUARIO.md"), "w",
                  encoding="utf-8") as handle:
            handle.write(u"# Manual\n\n## Início\n\n![Tela de login](img/CT-01_1.png)\n")
        self.png = b"\x89PNG\r\n\x1a\n" + b"\x01" * 100
        with open(os.path.join(self.root, "docs", "manual", "img", "CT-01_1.png"), "wb") as handle:
            handle.write(self.png)
        self.svc = self.docs_service.DocsService(self.root, LOG)

    def _image(self, name, method="GET"):
        ctx = self._bind("image", method=method)
        ctx.request.args = type(ctx.request.args)([name] if name is not None else [])
        result = self.docs.image()
        return ctx, result

    def test_imagem_em_fluxo_com_cabecalhos(self):
        ctx, result = self._image("CT-01_1.png")
        self.assertEqual(b"".join(result), self.png)
        self.assertEqual(ctx.response.headers["Content-Type"], "image/png")
        self.assertEqual(ctx.response.headers["Content-Length"], str(len(self.png)))
        self.assertEqual(ctx.response.headers["X-Content-Type-Options"], "nosniff")
        self.assertNotIn("Content-Disposition", ctx.response.headers)
        security.after_request(ctx)
        self.assertEqual(ctx.response.headers["Cache-Control"], "private, max-age=3600")
        for name, value in security.SECURITY_HEADERS.items():
            self.assertEqual(ctx.response.headers[name], value)

    def test_head(self):
        ctx, _result = self._image("CT-01_1.png", method="HEAD")
        self.assertEqual(ctx.response.headers["Content-Length"], str(len(self.png)))

    def test_nome_recusado_ou_ausente_da_404(self):
        for name in (None, "", "../MANUAL_DO_USUARIO.md", "CT-99_9.png", "a.jpg", ".x.png"):
            with self.subTest(name=name):
                with self.assertRaises(HTTP) as raised:
                    self._image(name)
                self.assertEqual(raised.exception.status, 404)

    def test_metodo_diferente_de_get_e_head_da_405(self):
        for method in ("POST", "PUT", "DELETE"):
            with self.subTest(method=method):
                with self.assertRaises(HTTP) as raised:
                    self._image("CT-01_1.png", method=method)
                self.assertEqual(raised.exception.status, 405)

    def test_inativo_da_403_com_warn(self):
        self.user = self._user([])
        self.user["active_user"] = False
        with mock.patch.object(self.docs, "_log") as log, self.assertRaises(HTTP) as raised:
            self._image("CT-01_1.png")
        self.assertEqual(raised.exception.status, 403)
        self.assertIn("manual", log.warning.call_args[0])

    def test_sem_login_vai_ao_login(self):
        with mock.patch.object(self.docs, "_require_login",
                               side_effect=HTTP(303, location="/login")), \
                self.assertRaises(HTTP) as raised:
            self._image("CT-01_1.png")
        self.assertEqual(raised.exception.status, 303)

    def test_manual_mostra_a_imagem_pela_rota(self):
        _ctx, html = self._render("manual")
        self._assert_no_inline(html)
        self.assertIn('<img src="/script_scheduling_service/docs/image/CT-01_1.png" '
                      'alt="Tela de login" class="sss-doc-img" loading="lazy">', html)

    def test_paginas_continuam_no_store(self):
        ctx, _html = self._render("manual")
        security.after_request(ctx)
        self.assertEqual(ctx.response.headers["Cache-Control"], "no-store")


class ExecGroupsControllerTest(unittest.TestCase):
    """Cadastro de grupos de execução (CR-042 G4): rotas, etapas do passo, ordem e situação."""

    # Seed FAKE: carga_diaria (1) em HOMOLOGACAO e PRODUCAO, com documento_cliente sigiloso;
    # cleanup_tmp (3) sem parâmetros.
    CARGA, CLEANUP = 1, 3
    SECRET = "segredo-do-cliente-123"

    def setUp(self):
        from sss.core import rbac  # pylint: disable=import-outside-toplevel
        from sss.core import security as core_sec  # pylint: disable=import-outside-toplevel
        from sss.persistence import repo_factory  # pylint: disable=import-outside-toplevel
        from sss.services import admin_exec_groups_service  # pylint: disable=import-outside-toplevel
        from sss.services import ticket_service  # pylint: disable=import-outside-toplevel
        from sss.web.controllers import admin_exec_groups  # pylint: disable=import-outside-toplevel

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
        self.groups = repo_factory.get("exec_groups")
        catalog = repo_factory.get("catalog")
        trigger = ticket_service.TicketService(catalog, repo_factory.get("tickets"), LOG)
        self.svc = admin_exec_groups_service.AdminExecGroupsService(
            self.groups, repo_factory.get("group_runs"), catalog, trigger,
            repo_factory.get("tickets").now, LOG)
        self.controller = admin_exec_groups
        self.ctx = rbac.user_context({
            "user_id": 1, "login": "admin", "profile_id": 1, "active_user": "Y",
            "active_profile": "Y", "is_admin": "N", "perm_version": 1,
            "features": ["MANAGE_EXEC_GROUPS"], "environments": [], "scripts": []})
        p_func = mock.patch.object(admin_exec_groups, "_require_func", return_value=self.ctx)
        p_func.start()
        self.addCleanup(p_func.stop)
        p_svc = mock.patch.object(admin_exec_groups.service, "_service", return_value=self.svc)
        p_svc.start()
        self.addCleanup(p_svc.stop)
        previous = app_context.get_config()
        self.addCleanup(app_context.set_config, previous)
        app_context.set_config(types.SimpleNamespace(
            app=types.SimpleNamespace(name="web0001"),
            web=types.SimpleNamespace(trusted_proxies=())))

    @staticmethod
    def _bind(function, method="GET", args=(), post=None, get=None):
        ctx = _context(controller="admin_exec_groups", function=function, method=method)
        ctx.request.args = Args(list(args))
        ctx.session.csrf_token = "token"
        ctx.response.env_label = "DEV"
        ctx.response.sss_menu = []
        ctx.response.sss_version = "test"
        ctx.response.sss_scripts = []
        ctx.response.flash = None
        if post:
            ctx.request.post_vars.update(post)
        if get:
            ctx.request.get_vars.update(get)
        context.bind(ctx)
        return ctx

    def _render(self, ctx, data):
        html = bootstrap.render_view(ctx, ctx.response.view or "admin_exec_groups/index.html",
                                     data)
        lowered = html.lower()
        self.assertNotIn("style=", lowered)
        self.assertIsNone(re.search(r"<script(?![^>]*\bsrc=)", lowered), "só script externo")
        for event in (" onclick=", " onchange=", " onsubmit=", " onload="):
            self.assertNotIn(event, lowered)
        return html

    def _post(self, function, post):
        ctx = self._bind(function, method="POST", post=post)
        with self.assertRaises(HTTP) as raised:
            getattr(self.controller, function)()
        self.assertEqual(raised.exception.status, 303, function)
        return ctx, raised.exception.headers["Location"]

    def _new_group(self, name=u"Fechamento"):
        _ctx, location = self._post("save", {"name": name})
        gid = int(location.rsplit("/", 1)[1])
        self.assertEqual(self.groups.get(gid)["name"], name)
        return gid

    def _version(self, gid):
        return self.svc.form(self.ctx, gid)["version"]

    def _add_step(self, gid, script_id=None, environment="PRODUCAO", extra=None):
        post = {"id": str(gid), "version": self._version(gid),
                "script_id": str(script_id or self.CLEANUP), "environment": environment,
                "on_failure": "STOP"}
        post.update(extra or {})
        ctx, location = self._post("save_step", post)
        self.assertTrue(location.endswith("/admin_exec_groups/form/%d" % gid), location)
        self.assertEqual(ctx.session.flash["kind"], "success")

    def _orders(self, gid):
        return [(s["step_order"], s["script_id"]) for s in self.groups.get(gid)["steps"]]

    def test_actions_registered(self):
        registry = bootstrap.controllers(types.SimpleNamespace(
            app=types.SimpleNamespace(name="web0001")))
        self.assertEqual(set(bootstrap.actions(registry["admin_exec_groups"])),
                         {"index", "form", "save", "step_form", "save_step", "step_up",
                          "step_down", "step_remove", "toggle_active"})

    def test_inclui_grupo_e_lista(self):
        ctx, location = self._post("save", {"name": u"Fechamento", "description": u"Mensal"})
        self.assertIn("/admin_exec_groups/form/", location)
        self.assertIn(u"inclua os passos", ctx.session.flash["message"])
        ctx = self._bind("index")
        html = self._render(ctx, self.controller.index())
        self.assertIn(u"Fechamento", html)
        self.assertIn(u"Nunca rodou", html)
        self.assertIn("/admin_exec_groups/form/", html)

    def test_cabecalho_com_erro_mantem_o_enviado(self):
        gid = self._new_group()
        ctx = self._bind("save", method="POST", post={
            "id": str(gid), "version": self._version(gid), "name": "",
            "description": u"Descrição nova"})
        page = self.controller.save()
        self.assertIn("name", page["errors"])
        self.assertEqual(page["group"]["description"], u"Descrição nova")
        html = self._render(ctx, page)
        self.assertIn('aria-invalid="true"', html)
        self.assertEqual(self.groups.get(gid)["name"], u"Fechamento")

    def test_passo_em_etapas_e_sigilosa_fora_do_html(self):
        gid = self._new_group()
        ctx = self._bind("step_form", args=[str(gid)])
        page = self.controller.step_form()
        self.assertEqual(page["data"]["stage"], "script")
        html = self._render(ctx, page)
        self.assertIn("/admin_exec_groups/step_form/%d?script_id=%d" % (gid, self.CARGA), html)
        ctx = self._bind("step_form", args=[str(gid)], get={"script_id": str(self.CARGA)})
        page = self.controller.step_form()
        self.assertEqual(page["data"]["stage"], "environment")
        html = self._render(ctx, page)
        self.assertIn("environment=HOMOLOGACAO", html)
        ctx = self._bind("step_form", args=[str(gid)],
                         get={"script_id": str(self.CARGA), "environment": "PRODUCAO"})
        page = self.controller.step_form()
        self.assertEqual(page["data"]["stage"], "questionnaire")
        html = self._render(ctx, page)
        self.assertIn('name="on_failure"', html)
        self.assertIn('name="p_documento_cliente"', html)
        self._add_step(gid, self.CARGA, extra={
            "p_data_ref": "2026-12-01", "p_modo_exec": "REAL",
            "p_documento_cliente": self.SECRET})
        ctx = self._bind("form", args=[str(gid)])
        html = self._render(ctx, self.controller.form())
        self.assertIn("documento_cliente=******", html)
        self.assertNotIn(self.SECRET, html)
        ctx = self._bind("step_form", args=[str(gid)], get={"step": "1"})
        page = self.controller.step_form()
        self.assertEqual(page["data"]["stage"], "questionnaire")
        html = self._render(ctx, page)
        self.assertNotIn(self.SECRET, html)
        self.assertIn(u"Valor sigiloso já salvo", html)
        self.assertIn('name="step_order" value="1"', html)

    def test_trocar_script_e_ambiente_na_edicao(self):
        gid = self._new_group()
        self._add_step(gid, self.CARGA, extra={
            "p_data_ref": "2026-12-01", "p_modo_exec": "REAL",
            "p_documento_cliente": self.SECRET})
        self._bind("step_form", args=[str(gid)], get={"step": "1", "choose": "script"})
        self.assertEqual(self.controller.step_form()["data"]["stage"], "script")
        self._bind("step_form", args=[str(gid)],
                   get={"step": "1", "script_id": str(self.CARGA), "choose": "environment"})
        self.assertEqual(self.controller.step_form()["data"]["stage"], "environment")
        self._bind("step_form", args=[str(gid)], get={"step": "1", "choose": "outro"})
        self.assertEqual(self.controller.step_form()["data"]["stage"], "questionnaire")

    def test_passo_com_erro_volta_ao_questionario(self):
        gid = self._new_group()
        ctx = self._bind("save_step", method="POST", post={
            "id": str(gid), "version": self._version(gid), "script_id": str(self.CARGA),
            "environment": "PRODUCAO", "on_failure": "CONTINUE", "p_modo_exec": "REAL",
            "p_data_ref": "2026-13-45"})
        page = self.controller.save_step()
        self.assertTrue(page["errors"])
        self.assertEqual(page["data"]["on_failure"], "CONTINUE")
        html = self._render(ctx, page)
        self.assertIn(u"Não foi possível salvar o passo", html)
        self.assertEqual(self.groups.get(gid)["steps"], [])

    def test_mover_remover_e_conflito(self):
        gid = self._new_group()
        self._add_step(gid, self.CLEANUP)
        self._add_step(gid, self.CARGA, extra={
            "p_data_ref": "2026-12-01", "p_modo_exec": "REAL",
            "p_documento_cliente": self.SECRET})
        old = self._version(gid)
        self._post("step_down", {"id": str(gid), "step_order": "1", "version": old})
        self.assertEqual(self._orders(gid), [(1, self.CARGA), (2, self.CLEANUP)])
        ctx, _location = self._post("step_up", {"id": str(gid), "step_order": "2",
                                                "version": old})
        self.assertEqual(ctx.session.flash["kind"], "warning", "versão velha")
        self.assertEqual(self._orders(gid), [(1, self.CARGA), (2, self.CLEANUP)])
        ctx, _location = self._post("step_up", {"id": str(gid), "step_order": "1",
                                                "version": self._version(gid)})
        self.assertEqual(ctx.session.flash["kind"], "warning", "já na ponta")
        ctx, _location = self._post("step_remove", {"id": str(gid), "step_order": "1",
                                                    "version": self._version(gid)})
        self.assertEqual(ctx.session.flash["kind"], "success")
        self.assertEqual(self._orders(gid), [(1, self.CLEANUP)])

    def test_desativar_e_reativar(self):
        gid = self._new_group()
        ctx, location = self._post("toggle_active", {"id": str(gid),
                                                     "version": self._version(gid)})
        self.assertTrue(location.endswith("/admin_exec_groups/form/%d" % gid))
        self.assertIn(u"desativado", ctx.session.flash["message"])
        self.assertEqual(self.groups.get(gid)["active"], "N")
        ctx = self._bind("form", args=[str(gid)])
        html = self._render(ctx, self.controller.form())
        self.assertIn(u"Reativar", html)
        self._post("toggle_active", {"id": str(gid), "version": self._version(gid)})
        self.assertEqual(self.groups.get(gid)["active"], "Y")

    def test_inexistente_e_404(self):
        gid = self._new_group()
        for function, args, get in (("form", ["999"], None), ("form", ["abc"], None),
                                    ("step_form", ["999"], None),
                                    ("step_form", [str(gid)], {"step": "7"})):
            self._bind(function, args=args, get=get)
            with self.assertRaises(HTTP) as raised:
                getattr(self.controller, function)()
            self.assertEqual(raised.exception.status, 404, (function, args))

    def test_escrita_so_por_post(self):
        for function in ("save", "save_step", "step_up", "step_down", "step_remove",
                         "toggle_active"):
            self._bind(function, method="GET")
            with self.assertRaises(HTTP) as raised:
                getattr(self.controller, function)()
            self.assertEqual(raised.exception.status, 405, function)

    def test_sem_funcionalidade_e_403(self):
        from sss.core import rbac  # pylint: disable=import-outside-toplevel
        gid = self._new_group()
        no_feature = rbac.user_context({
            "user_id": 2, "login": "op", "profile_id": 2, "active_user": "Y",
            "active_profile": "Y", "is_admin": "N", "perm_version": 1,
            "features": ["EXEC_SCRIPT"], "environments": [], "scripts": []})
        post = {"id": str(gid), "name": u"Outro", "step_order": "1",
                "version": self._version(gid)}
        with mock.patch.object(self.controller, "_require_func", return_value=no_feature):
            for function, method in (("index", "GET"), ("form", "GET"), ("save", "POST"),
                                     ("step_form", "GET"), ("save_step", "POST"),
                                     ("step_up", "POST"), ("step_down", "POST"),
                                     ("step_remove", "POST"), ("toggle_active", "POST")):
                self._bind(function, method=method, args=[str(gid)], post=post)
                with self.assertRaises(HTTP) as raised:
                    getattr(self.controller, function)()
                self.assertEqual(raised.exception.status, 403, function)
        self.assertEqual(self.groups.get(gid)["name"], u"Fechamento")
        self.assertEqual(self.groups.get(gid)["active"], "Y")


class GroupRunsControllerTest(unittest.TestCase):
    """Execuções de Grupos (CR-042 G5): lista, disparo, detalhe, cancelar, retomar e o ticket."""

    CLEANUP = 3

    def setUp(self):
        from sss.core import security as core_sec  # pylint: disable=import-outside-toplevel
        from sss.persistence import repo_factory  # pylint: disable=import-outside-toplevel
        from sss.services import admin_exec_groups_service  # pylint: disable=import-outside-toplevel
        from sss.services import auth_service  # pylint: disable=import-outside-toplevel
        from sss.services import exec_groups_service  # pylint: disable=import-outside-toplevel
        from sss.services import ticket_service  # pylint: disable=import-outside-toplevel
        from sss.web.controllers import exec_groups  # pylint: disable=import-outside-toplevel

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
        catalog, tickets = repo_factory.get("catalog"), repo_factory.get("tickets")
        self.runs = repo_factory.get("group_runs")
        self.tickets = tickets
        self.store = repo_factory._fake_store  # pylint: disable=protected-access
        auth = auth_service.AuthService(repo_factory.get("users"), repo_factory.get("rbac"),
                                        catalog, repo_factory.get("audit"), 5, 900, LOG)
        self.admin = auth.revalidate({"user_id": 1, "login": "admin", "profile_id": 1,
                                      "perm_version": 1, "session_epoch": 0})
        self.trigger = ticket_service.TicketService(catalog, tickets, LOG,
                                                    group_runs=self.runs)
        admin_svc = admin_exec_groups_service.AdminExecGroupsService(
            repo_factory.get("exec_groups"), self.runs, catalog, self.trigger, tickets.now, LOG)
        self.gid, _errors = admin_svc.save(self.admin, "10.0.0.1", None, {"name": u"Fechamento"})
        admin_svc.save_step(self.admin, "10.0.0.1", self.gid, None, {
            "version": admin_svc.form(self.admin, self.gid)["version"],
            "script_id": str(self.CLEANUP), "environment": "PRODUCAO", "on_failure": "STOP"})
        self.svc = exec_groups_service.ExecGroupsService(
            repo_factory.get("exec_groups"), self.runs, catalog, tickets, LOG)
        self.controller = exec_groups
        for name in ("_require_func", "_require_any_func"):
            patcher = mock.patch.object(exec_groups, name, return_value=self.admin)
            patcher.start()
            self.addCleanup(patcher.stop)
        p_svc = mock.patch.object(exec_groups.service, "_service", return_value=self.svc)
        p_svc.start()
        self.addCleanup(p_svc.stop)
        previous = app_context.get_config()
        self.addCleanup(app_context.set_config, previous)
        app_context.set_config(types.SimpleNamespace(
            app=types.SimpleNamespace(name="web0001"),
            web=types.SimpleNamespace(trusted_proxies=(), log_poll_interval_s=5)))

    @staticmethod
    def _bind(function, method="GET", args=(), post=None, get=None, controller="exec_groups"):
        ctx = _context(controller=controller, function=function, method=method)
        ctx.request.args = Args(list(args))
        ctx.session.csrf_token = "token"
        ctx.response.env_label = "DEV"
        ctx.response.sss_menu = []
        ctx.response.sss_version = "test"
        ctx.response.sss_scripts = []
        ctx.response.flash = None
        if post:
            ctx.request.post_vars.update(post)
        if get:
            ctx.request.get_vars.update(get)
        context.bind(ctx)
        return ctx

    def _render(self, ctx, view, data):
        html = bootstrap.render_view(ctx, view, data)
        lowered = html.lower()
        self.assertNotIn("style=", lowered)
        self.assertIsNone(re.search(r"<script(?![^>]*\bsrc=)", lowered), "só script externo")
        for event in (" onclick=", " onchange=", " onsubmit=", " onload="):
            self.assertNotIn(event, lowered)
        return html

    def _post(self, function, post, args=()):
        ctx = self._bind(function, method="POST", post=post, args=args)
        with self.assertRaises(HTTP) as raised:
            getattr(self.controller, function)()
        self.assertEqual(raised.exception.status, 303, function)
        return ctx, raised.exception.headers["Location"]

    def _dispatch(self):
        ctx, location = self._post("run", {"id": str(self.gid), "priority": "2"},
                                   args=[str(self.gid)])
        self.assertEqual(ctx.session.flash["kind"], "success")
        return int(location.rsplit("/", 1)[1])

    def test_actions_registered(self):
        registry = bootstrap.controllers(types.SimpleNamespace(
            app=types.SimpleNamespace(name="web0001")))
        self.assertEqual(set(bootstrap.actions(registry["exec_groups"])),
                         {"index", "run", "view", "cancel", "resume"})

    def test_lista_disparo_e_detalhe(self):
        ctx = self._bind("index")
        html = self._render(ctx, "exec_groups/index.html", self.controller.index())
        self.assertIn("/exec_groups/run/%d" % self.gid, html)
        self.assertIn(u"Nenhuma execução de grupo", html)
        ctx = self._bind("run", args=[str(self.gid)])
        html = self._render(ctx, "exec_groups/run.html", self.controller.run())
        self.assertIn('name="priority"', html)
        self.assertIn('name="_csrf"', html)
        run_id = self._dispatch()
        ctx = self._bind("index")
        html = self._render(ctx, "exec_groups/index.html", self.controller.index())
        self.assertIn("/exec_groups/view/%d" % run_id, html)
        ctx = self._bind("view", args=[str(run_id)])
        html = self._render(ctx, "exec_groups/view.html", self.controller.view())
        self.assertIn(u"Cancelar execução", html)
        self.assertNotIn(u"Retomar execução", html)
        ctx = self._bind("run", args=[str(self.gid)])
        html = self._render(ctx, "exec_groups/run.html", self.controller.run())
        self.assertIn(u"já está em andamento", html)
        ctx, location = self._post("run", {"id": str(self.gid), "priority": "2"},
                                   args=[str(self.gid)])
        self.assertEqual(ctx.session.flash["kind"], "warning", "D-G3")
        self.assertTrue(location.endswith("/exec_groups/index"))

    def test_prioridade_invalida_volta_ao_formulario(self):
        ctx = self._bind("run", method="POST", args=[str(self.gid)],
                         post={"id": str(self.gid), "priority": "9"})
        page = self.controller.run()
        self.assertIn("priority", page["errors"])
        html = self._render(ctx, "exec_groups/run.html", page)
        self.assertIn('aria-invalid="true"', html)
        self.assertIsNone(self.runs.running_for_group(self.gid))

    def test_cancelar_retomar_e_linha_no_ticket(self):
        run_id = self._dispatch()
        ticket_id = self.runs.get(run_id)["steps"][0]["ticket_id"]
        ctx, _location = self._post("cancel", {"id": str(run_id)})
        self.assertIn(u"cancelado", ctx.session.flash["message"])
        run = self.store.group_runs[run_id]
        run["status"], run["finished_at"] = "CANCELLED", self.store.now()
        for row in self.store.group_run_steps.values():
            if row["run_id"] == run_id:
                row["status"] = "CANCELLED"
        ctx = self._bind("view", args=[str(run_id)])
        html = self._render(ctx, "exec_groups/view.html", self.controller.view())
        self.assertIn(u"Retomar execução", html)
        ctx, _location = self._post("resume", {"id": str(run_id)})
        self.assertIn(u"Execução retomada no passo 1", ctx.session.flash["message"])
        new_ticket = self.runs.get(run_id)["steps"][0]["ticket_id"]
        self.assertNotEqual(new_ticket, ticket_id)
        ctx = self._bind("detail", args=[str(new_ticket)], controller="tickets")
        data = {"ticket": self.trigger.detail(self.admin, new_ticket),
                "log_viewer": {"url_chunk": "/c", "download_url": "/d", "interval_s": 5,
                               "max_chars": 1000}}
        html = bootstrap.render_view(ctx, "tickets/detail.html", data)
        self.assertIn(u"Passo 1 de 1 do grupo Fechamento", html)
        self.assertIn("/exec_groups/view/%d" % run_id, html)

    def test_inexistente_e_404(self):
        for function, args in (("view", ["999"]), ("view", ["abc"]), ("run", ["999"])):
            self._bind(function, args=args)
            with self.assertRaises(HTTP) as raised:
                getattr(self.controller, function)()
            self.assertEqual(raised.exception.status, 404, (function, args))

    def test_escrita_so_por_post(self):
        for function in ("cancel", "resume"):
            self._bind(function, method="GET")
            with self.assertRaises(HTTP) as raised:
                getattr(self.controller, function)()
            self.assertEqual(raised.exception.status, 405, function)

    def test_sem_funcionalidade_e_403(self):
        from sss.core import rbac  # pylint: disable=import-outside-toplevel
        run_id = self._dispatch()
        nobody = rbac.user_context({
            "user_id": 2, "login": "op", "profile_id": 2, "active_user": "Y",
            "active_profile": "Y", "is_admin": "N", "perm_version": 1,
            "features": ["VIEW_AUDIT"], "environments": [], "scripts": []})
        with mock.patch.object(self.controller.service, "_service", return_value=self.svc):
            for function, method, args in (("index", "GET", ()),
                                           ("run", "GET", [str(self.gid)]),
                                           ("run", "POST", [str(self.gid)]),
                                           ("view", "GET", [str(run_id)]),
                                           ("cancel", "POST", ()), ("resume", "POST", ())):
                self._bind(function, method=method, args=args,
                           post={"id": str(run_id), "priority": "2"})
                with mock.patch.object(self.controller, "_require_func", return_value=nobody), \
                        mock.patch.object(self.controller, "_require_any_func",
                                          return_value=nobody):
                    with self.assertRaises(HTTP) as raised:
                        getattr(self.controller, function)()
                self.assertEqual(raised.exception.status, 403, (function, method))
        self.assertEqual(self.runs.get(run_id)["status"], "RUNNING")


class ScriptInputsControllerTest(unittest.TestCase):
    """Tela Entradas de Scripts (SCRIPT_INPUT_ACCESS): rotas, CSP, body_limit e RBAC."""

    def setUp(self):
        import shutil  # pylint: disable=import-outside-toplevel
        import tempfile  # pylint: disable=import-outside-toplevel
        from sss.core import rbac  # pylint: disable=import-outside-toplevel
        from sss.core import security as core_sec  # pylint: disable=import-outside-toplevel
        from sss.persistence import repo_factory  # pylint: disable=import-outside-toplevel
        from sss.services import script_inputs_service  # pylint: disable=import-outside-toplevel
        from sss.web.controllers import inputs  # pylint: disable=import-outside-toplevel

        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="sss_inputs_ctl_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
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
        self.controller = inputs
        self.svc = script_inputs_service.ScriptInputsService(
            self.catalog, self.audit, os.path.join(self.tmp, "inputs"), 1024 * 1024, LOG
        )
        self.admin = rbac.user_context({
            "user_id": 1, "login": "admin", "profile_id": 1,
            "active_user": "Y", "active_profile": "Y", "is_admin": "Y",
            "perm_version": 1, "features": ["SCRIPT_INPUT_ACCESS", "MANAGE_SCRIPTS"],
            "environments": [], "scripts": [],
        })
        self.scoped = rbac.user_context({
            "user_id": 2, "login": "op.prod", "profile_id": 2,
            "active_user": "Y", "active_profile": "Y", "is_admin": "N",
            "perm_version": 1, "features": ["SCRIPT_INPUT_ACCESS"],
            "environments": ["PRODUCAO"], "scripts": [1],
        })
        self.denied = rbac.user_context({
            "user_id": 3, "login": "consulta", "profile_id": 3,
            "active_user": "Y", "active_profile": "Y", "is_admin": "N",
            "perm_version": 1, "features": ["VIEW_LOGS"],
            "environments": ["PRODUCAO"], "scripts": [1],
        })
        previous = app_context.get_config()
        self.addCleanup(app_context.set_config, previous)
        app_context.set_config(types.SimpleNamespace(
            app=types.SimpleNamespace(name="web0001"),
            web=types.SimpleNamespace(trusted_proxies=()),
            storage=types.SimpleNamespace(
                upload_max_size_mb=15360,
                script_upload_max_size_mb=1024,
                input_base_dir=os.path.join(self.tmp, "inputs"),
            ),
        ))

    @staticmethod
    def _bind(controller, function, method="GET", get=None, post=None, body=b""):
        ctx = _context(controller=controller, function=function, method=method, body=body)
        ctx.session.csrf_token = "tok"
        ctx.response.env_label = "DEV"
        ctx.response.sss_menu = []
        ctx.response.sss_version = "test"
        ctx.response.sss_scripts = []
        ctx.response.flash = None
        if get:
            ctx.request.get_vars.update(get)
        if post:
            ctx.request.post_vars.update(post)
        context.bind(ctx)
        return ctx

    def test_controller_registrado_e_body_limit(self):
        from sss.config import sss_config  # pylint: disable=import-outside-toplevel
        cfg = app_context.require_config()
        self.assertIn("inputs", bootstrap.controllers(cfg))
        self.assertEqual(
            security.body_limit("inputs", "send", logged=True),
            sss_config.upload_max_size_bytes(cfg) + security.POST_MARGIN_BYTES,
        )
        self.assertEqual(
            security.body_limit("inputs", "send", logged=False),
            security.DEFAULT_POST_MAX_BYTES + security.POST_MARGIN_BYTES,
        )

    def test_index_renderiza_sem_inline_e_com_atalho_no_cadastro(self):
        ctx = self._bind("inputs", "index", get={"script_id": "1"})
        with mock.patch.object(self.controller, "_require_func", return_value=self.admin), \
                mock.patch.object(self.controller.explorer, "_service", return_value=self.svc):
            data = self.controller.index()
        html = bootstrap.render_view(ctx, "inputs/index.html", data)
        self.assertIn('data-component="uploadExplorer"', html)
        self.assertIn("SSS_SCRIPT_INPUT_DIR", html)
        self.assertIn("script_1", html)
        self.assertNotIn("style=", html)
        self.assertNotIn("<script>", html)

        # Atalho na tela de edicao de script.
        from sss.web.controllers import admin_scripts  # pylint: disable=import-outside-toplevel
        fctx = self._bind("admin_scripts", "form")
        scr = dict(self.catalog.scripts_get(1), version="v1", active_schedules=0,
                   profiles_selection=[], environments_selection=[],
                   parameters_links=[], parameters_available=[], parameters_version="pv1",
                   validation_note="ok", input_dir_name="script_1",
                   input_dir_path=os.path.join(self.tmp, "inputs", "script_1"))
        page_yes = admin_scripts._form_page(self.admin, scr)
        html_yes = bootstrap.render_view(fctx, "admin_scripts/form.html", page_yes)
        self.assertIn(u"Entradas do script", html_yes)
        self.assertIn("/inputs/index?script_id=1", html_yes)

        no_inputs = dict(self.admin, is_admin=False, features=frozenset(["MANAGE_SCRIPTS"]))
        page_no = admin_scripts._form_page(no_inputs, scr)
        html_no = bootstrap.render_view(fctx, "admin_scripts/form.html", page_no)
        self.assertNotIn(u"Entradas do script", html_no)

    def test_escopo_404_rbac_403_e_operacoes_basicas(self):
        import io  # pylint: disable=import-outside-toplevel
        # 403 sem SCRIPT_INPUT_ACCESS.
        self._bind("inputs", "index")
        with mock.patch.object(self.controller, "_require_func", return_value=self.denied), \
                mock.patch.object(self.controller.explorer, "_service", return_value=self.svc):
            with self.assertRaises(HTTP) as raised:
                self.controller.index()
        self.assertEqual(raised.exception.status, 403)

        # 404 para script fora do escopo do perfil.
        self._bind("inputs", "index", get={"script_id": "2"})
        with mock.patch.object(self.controller, "_require_func", return_value=self.scoped), \
                mock.patch.object(self.controller.explorer, "_service", return_value=self.svc):
            with self.assertRaises(HTTP) as raised:
                self.controller.index()
        self.assertEqual(raised.exception.status, 404)

        # Fluxo mkdir -> send -> download -> download_zip -> delete.
        p_svc = mock.patch.object(self.controller.explorer, "_service", return_value=self.svc)
        p_fn = mock.patch.object(self.controller, "_require_func", return_value=self.scoped)
        with p_svc, p_fn:
            mctx = self._bind(
                "inputs", "mkdir", method="POST", body=b"_csrf=t",
                post={"script_id": "1", "subpath": "", "folder_name": "lote"},
            )
            with self.assertRaises(HTTP) as redir:
                self.controller.mkdir()
            self.assertEqual(redir.exception.status, 303)
            self.assertEqual(mctx.session.flash["kind"], "success")

            sctx = self._bind(
                "inputs", "send", method="POST", body=b"_csrf=t",
                post={
                    "script_id": "1", "subpath": "lote", "replace": "",
                    "file": types.SimpleNamespace(filename="arq.csv", file=io.BytesIO(b"a;b\n")),
                },
            )
            with self.assertRaises(HTTP) as redir2:
                self.controller.send()
            self.assertEqual(redir2.exception.status, 303)
            self.assertEqual(sctx.session.flash["kind"], "success")

            self._bind(
                "inputs", "download", get={"script_id": "1", "subpath": "lote", "name": "arq.csv"}
            )
            body = b"".join(self.controller.download())
            self.assertEqual(body, b"a;b\n")

            self._bind("inputs", "download_zip", get={"script_id": "1", "subpath": ""})
            zbody = b"".join(self.controller.download_zip())
            self.assertTrue(zbody.startswith(b"PK"))

            xctx = self._bind(
                "inputs", "delete", method="POST", body=b"_csrf=t",
                post={"script_id": "1", "subpath": "lote", "name": "arq.csv"},
            )
            with self.assertRaises(HTTP) as redir3:
                self.controller.delete()
            self.assertEqual(redir3.exception.status, 303)
            self.assertEqual(xctx.session.flash["kind"], "success")


if __name__ == "__main__":
    unittest.main()
