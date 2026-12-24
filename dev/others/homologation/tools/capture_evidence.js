/**
 * capture_evidence.js
 * Evidencias reais da homologacao: executa os casos de teste do manual de UI Freeze adaptados ao banco DEV
 * (Oracle) e ao agente real, captura as figuras e confere na propria pagina o resultado esperado.
 * Rodadas: 2026-10-22 (CR-016), 2026-10-23 (CR-017: telas de operacao, agendamento e producao no cadastro)
 * e 2026-10-23 rodada 2 (CR-018: regras de cancelamento e de filtro, avisos de cadastro, nomes e desempenho)
 * e rodada 3 (CR-019 pasta de trabalho e CR-020 telas de Saidas e de Entrada: CT-28 a CT-30).
 *
 * Uso (servidor web do DEV no ar, agente real no ar):
 *   node capture_evidence.js            -> todos os casos, na ordem (PREPARO, CT-01 ... CT-47, CT-49, ENCERRAMENTO)
 *   node capture_evidence.js CT-01 CT-05 -> so os CTs pedidos (o estado fica em <saida>/state.json)
 *
 * Massa propria (depois do 11966d7, seed com ADMINISTRADOR/OPERADOR/CONSULTA e admin/op.prod/consulta): o caso
 *   PREPARO cria ou reaproveita, pela tela, o perfil HOMOLOG_RESTRITO e o usuario homolog.restrito (ver
 *   PRF_RESTRITO); o ENCERRAMENTO desativa o usuario. Repetir um caso dele depois do ENCERRAMENTO: PREPARO antes.
 * Senhas: nunca no codigo nem no log.
 *   - senha inicial dos usuarios do seed: lida do docs/DEPLOYMENT.md (secao 5.3, documentada); a mesma do
 *     usuario homolog.restrito (redefinida pelo PREPARO);
 *   - senha nova do admin (troca valida do CT-01): arquivo SSS_ADMIN_NEW_PASSWORD_FILE (padrao ~/.sss_homolog_pw, 0600).
 *   - SSS_ADMIN_RESET=seed: no encerramento, o admin volta a senha inicial (instalacao que a mantem).
 *   - SSS_ADMIN_START=new: o admin ja esta com a senha nova (rodada repetida no mesmo banco); o CT-01 troca
 *     a senha nova por ela mesma.
 * Data da rodada: SSS_EVIDENCE_DATE (AAAAMMDD, padrao a data do dia): carimbo HOMOLOG_<data> dos registros criados.
 * Rodada no mesmo dia: SSS_EVIDENCE_ROUND (ex.: 2): carimbo HOMOLOG_<data>R<n> e pasta evidence_<data>_r<n>.
 * Saida: SSS_EVIDENCE_DIR (padrao dev/others/homologation/evidence_<data>[_r<n>]): <CT>_<n>.png, results.json, state.json.
 * Instalacao homologada: SSS_APP_ROOT (padrao este repositorio, o DEV); com a raiz de um PROD instalado pelo pacote
 *   (CR-033), o roteiro le instance/ e var/ de la e confere a tela do <TIPO> (a pasta acima da raiz).
 * Instalacao em outro servidor (DEPLOYMENT-SERVER): SSS_REMOTE_HOST (conta@servidor) e, com salto,
 *   SSS_REMOTE_JUMP (conta@bastion). O disco da instalacao (configs, pastas do agente) e lido por ssh, so com
 *   chave; SSS_APP_ROOT e a raiz no servidor e SSS_BASE_URL chega ao web (ex.: um tunel). Os interpretadores
 *   do CT-32 vem de SSS_HOM_* (ver HOM abaixo).
 * Agente de cada ambiente (Etapa 2): o seed DEFAULT_AGENT_ENVS; vinculo mudado na tela vai em SSS_AGENT_BY_ENV.
 * health do CT-47: SSS_PYTHON (padrao python3) roda scripts/health.py na raiz da instalacao.
 * CT-48 (disruptivo, fora da ordem): so no DEV local com SSS_HOMOLOG_DISRUPTIVE=1; para e religa os agentes.
 */
const fs = require('fs');
const os = require('os');
const path = require('path');

function loadPuppeteer() {
    const candidates = [process.env.PUPPETEER_MODULE, 'puppeteer',
        path.join(os.homedir(), '.npm/_npx/668c188756b835f3/node_modules/puppeteer')].filter(Boolean);
    for (const c of candidates) {
        try { return require(c); } catch (e) { /* tenta o proximo */ }
    }
    console.error('Puppeteer nao encontrado (defina PUPPETEER_MODULE).');
    process.exit(2);
}
const puppeteer = loadPuppeteer();

// Disco da instalacao homologada: local (fs) ou, com SSS_REMOTE_HOST, por ssh (so com chave, BatchMode).
const { execFileSync } = require('child_process');
const REMOTE_HOST = process.env.SSS_REMOTE_HOST || '';
const REMOTE_JUMP = process.env.SSS_REMOTE_JUMP || '';
function remoteSh(script) {
    const opts = ['-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15', '-o', 'HostKeyAlgorithms=+ssh-rsa',
        '-o', 'PubkeyAcceptedAlgorithms=+ssh-rsa'];
    const args = REMOTE_JUMP ? [...opts, REMOTE_JUMP, `ssh -o BatchMode=yes ${REMOTE_HOST} bash -s`]
        : [...opts, REMOTE_HOST, 'bash -s'];
    // Codigo 255 e falha da conexao (nao do comando): ate 3 tentativas, com 3 s entre elas (bastion com muitas
    // conexoes seguidas).
    for (let attempt = 1; ; attempt++) {
        try {
            return execFileSync('ssh', args, { input: script, stdio: ['pipe', 'pipe', 'ignore'], maxBuffer: 64 * 1024 * 1024 });
        } catch (e) {
            if (e.status !== 255 || attempt >= 3) throw e;
            execFileSync('sleep', ['3']);
        }
    }
}
const shq = (s) => "'" + String(s).replace(/'/g, "'\\''") + "'";
const remoteFs = {
    existsSync: (p) => remoteSh(`[ -e ${shq(p)} ] && echo 1 || echo 0`).toString().trim() === '1',
    lstatExistsSync: (p) => remoteSh(`([ -L ${shq(p)} ] || [ -e ${shq(p)} ]) && echo 1 || echo 0`).toString().trim() === '1',
    readFileSync: (p, enc) => { const b = remoteSh(`cat ${shq(p)}`); return enc ? b.toString(enc) : b; },
    writeFileSync: (p, content) => {
        const b64 = Buffer.from(content).toString('base64');
        remoteSh(`printf '%s' ${shq(b64)} | base64 -d > ${shq(p)} && chmod 0640 ${shq(p)}`);
    },
    readdirSync: (p, o) => {
        const lines = remoteSh(`find ${shq(p)} -mindepth 1 -maxdepth 1 -printf '%y %f\\n'`).toString()
            .split('\n').filter(Boolean);
        if (!(o && o.withFileTypes)) return lines.map((l) => l.slice(2));
        return lines.map((l) => ({ name: l.slice(2), isDirectory: () => l[0] === 'd', isFile: () => l[0] === 'f' }));
    },
    statSync: (p) => ({ mode: parseInt(remoteSh(`stat -c %a ${shq(p)}`).toString().trim(), 8) }),
    symlinkSync: (target, linkPath) => { remoteSh(`ln -sfn ${shq(target)} ${shq(linkPath)}`); },
    rmSync: (p) => { remoteSh(`rm -f ${shq(p)}`); },
    rmRfSync: (p) => { remoteSh(`rm -rf ${shq(p)}`); },
};
const localFs = {
    existsSync: (p) => fs.existsSync(p),
    lstatExistsSync: (p) => { try { fs.lstatSync(p); return true; } catch (e) { return false; } },
    readFileSync: (p, enc) => fs.readFileSync(p, enc),
    writeFileSync: (p, content) => { fs.writeFileSync(p, content); fs.chmodSync(p, 0o640); },
    readdirSync: (p, o) => fs.readdirSync(p, o),
    statSync: (p) => fs.statSync(p),
    symlinkSync: (target, linkPath) => {
        try { fs.unlinkSync(linkPath); } catch (e) { /* nao existia */ }
        fs.symlinkSync(target, linkPath);
    },
    rmSync: (p) => { try { fs.unlinkSync(p); } catch (e) { /* ja removido */ } },
    rmRfSync: (p) => { fs.rmSync(p, { recursive: true, force: true }); },
};
const dfs = REMOTE_HOST ? remoteFs : localFs;

const APP = path.resolve(process.env.SSS_APP_ROOT || path.join(__dirname, '..', '..', '..', '..'));
// <TIPO> da instalacao (CR-028, D12): DEV mostra a faixa de ambiente; PROD so o rodape.
const INSTALL_TYPE = path.basename(path.dirname(APP));
const BASE_URL = process.env.SSS_BASE_URL || 'http://127.0.0.1:18000/script_scheduling_service';
// Padrao: a data local do dia (revisao do CR-032: o padrao fixo antigo, 20261023, sobrescrevia aquela evidencia).
const TODAY = new Date();
const RUN_DATE = process.env.SSS_EVIDENCE_DATE || `${TODAY.getFullYear()}${String(TODAY.getMonth() + 1).padStart(2, '0')}`
    + String(TODAY.getDate()).padStart(2, '0');
const RUN_DATE_BR = `${RUN_DATE.slice(6, 8)}/${RUN_DATE.slice(4, 6)}/${RUN_DATE.slice(0, 4)}`;
const ROUND = process.env.SSS_EVIDENCE_ROUND || '';
const OUT_DIR = process.env.SSS_EVIDENCE_DIR ||
    path.join(__dirname, '..', `evidence_${RUN_DATE}${ROUND ? '_r' + ROUND : ''}`);  // dev/others/homologation
const CHROME = process.env.SSS_CHROME ||
    path.join(os.homedir(), '.cache/puppeteer/chrome/linux-131.0.6778.204/chrome-linux64/chrome');
// Agente e pastas lidos do config do agente do DEV (CR-028: instance/<nome>/config.ini, por padrao agente0001;
// SSS_AGENT_NAME troca o nome). Sem a chave no arquivo, a pasta sai de var/<nome>/, como no sss_config.
// CR-040 C6: a pasta base dos scripts e a [storage] script_base_dir do instance/common.ini, e a do
// config.ini do processo vale no lugar dela (como no sss_config); [agent] nao existe mais no arquivo.
function readAgentConfig(file) {
    const values = {};
    const common = path.join(path.dirname(path.dirname(file)), 'common.ini');
    for (const f of [common, file]) {
        if (f === common && !dfs.existsSync(f)) continue;
        let section = '';
        for (const raw of dfs.readFileSync(f, 'utf8').split('\n')) {
            const line = raw.replace(/\s[;#].*$/, '').trim();
            const sec = line.match(/^\[(.+)\]$/);
            if (sec) { section = sec[1]; continue; }
            const kv = line.match(/^([A-Za-z_]+)\s*=\s*(.*)$/);
            if (!kv) continue;
            if ((section === 'storage' && (kv[1] === 'script_base_dir' || kv[1] === 'input_base_dir')) ||
                (section === 'app' && kv[1] === 'name')) {
                values[kv[1]] = kv[2].trim();
            }
        }
    }
    return values;
}
const AGENT_NAME = process.env.SSS_AGENT_NAME || 'agente0001';
const AGENT_CFG = readAgentConfig(path.join(APP, 'instance', AGENT_NAME, 'config.ini'));
const AGENT_VAR = path.join(APP, 'var', AGENT_CFG.name || AGENT_NAME);
const AGENT_ID = AGENT_CFG.name;
// Etapa 2 (D6): o agente de cada ambiente vem do vinculo no banco (tbsss_agent_envs), nao mais do config.ini.
// O roteiro roda sobre banco recriado, entao vale o seed (DEFAULT_AGENT_ENVS de ddl_builder.py, lido da
// instalacao); se o vinculo foi mudado na tela Agentes por Ambiente, informe-o em SSS_AGENT_BY_ENV
// (ex.: "GFPREPROD=agente0001,CLONE1=agente0002"). Sem agente para o ambiente, vale o AGENT_ID.
const AGENT_BY_ENV = {};
if (process.env.SSS_AGENT_BY_ENV) {
    for (const pair of process.env.SSS_AGENT_BY_ENV.split(',')) {
        const [env, agent] = pair.split('=').map((x) => (x || '').trim());
        if (env && agent) AGENT_BY_ENV[env] = agent;
    }
} else {
    const ddl = dfs.readFileSync(path.join(APP, 'src', 'sss', 'persistence', 'ddl_builder.py'), 'utf8');
    const block = (ddl.match(/^DEFAULT_AGENT_ENVS = \(([\s\S]*?)^\)/m) || [])[1] || '';
    for (const m of block.matchAll(/\("(agente[^"]*)",\s*\(([^)]*)\)\)/g)) {
        for (const e of m[2].split(',').map((x) => x.trim().replace(/"/g, '')).filter(Boolean)) AGENT_BY_ENV[e] = m[1];
    }
}
const agentOf = (env) => AGENT_BY_ENV[env] || AGENT_ID;
const SHARED_BASE = path.join(APP, 'var', 'shared');
const INPUT_BASE = path.resolve(APP, AGENT_CFG.input_base_dir || path.join('var', 'inputs'));
const MASSA_DIR = path.join(SHARED_BASE, 'homolog_massa');
const WORKS_DIR = path.join(AGENT_VAR, 'works');
// Pasta base dos scripts (CR-023; CR-040 C6): [storage] script_base_dir, relativa a raiz quando nao absoluta;
// vazia ou ausente, scripts_ambiente/ da raiz (DEPLOYMENT §1.3).
const SCRIPT_BASE = path.resolve(APP, AGENT_CFG.script_base_dir || 'scripts_ambiente');
if (!AGENT_ID) {
    throw new Error(`instance/${AGENT_NAME}/config.ini sem [app] name`);
}
const STAMP = `HOMOLOG_${RUN_DATE}${ROUND ? 'R' + ROUND : ''}`;
const ADMIN_STARTS_NEW = process.env.SSS_ADMIN_START === 'new';
// SSS_ADMIN_RESET=seed: no encerramento, o admin volta a senha inicial do seed (ver o ENCERRAMENTO).
const ADMIN_RESET_SEED = process.env.SSS_ADMIN_RESET === 'seed';

const deployDoc = dfs.readFileSync(path.join(APP, 'docs', 'DEPLOYMENT.md'), 'utf8');
const SEED_PASS = (deployDoc.match(/senha inicial `([^`]+)`/) || [])[1];
const NEW_PASS_FILE = process.env.SSS_ADMIN_NEW_PASSWORD_FILE || path.join(os.homedir(), '.sss_homolog_pw');
const NEW_PASS = fs.existsSync(NEW_PASS_FILE) ? fs.readFileSync(NEW_PASS_FILE, 'utf8').replace(/\s+$/, '') : null;
if (!SEED_PASS || !NEW_PASS) {
    console.error('Senha inicial (DEPLOYMENT.md) ou arquivo da senha nova do admin ausente.');
    process.exit(2);
}

fs.mkdirSync(OUT_DIR, { recursive: true });
const STATE_FILE = path.join(OUT_DIR, 'state.json');
const RESULTS_FILE = path.join(OUT_DIR, 'results.json');
const state = fs.existsSync(STATE_FILE) ? JSON.parse(fs.readFileSync(STATE_FILE, 'utf8')) : { adminNew: ADMIN_STARTS_NEW, tickets: {} };
const results = fs.existsSync(RESULTS_FILE) ? JSON.parse(fs.readFileSync(RESULTS_FILE, 'utf8')) : {};
function saveState() { fs.writeFileSync(STATE_FILE, JSON.stringify(state, null, 2)); }
function saveResults() { fs.writeFileSync(RESULTS_FILE, JSON.stringify(results, null, 2)); }

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let browser;
let page;
let ct = null; // CT corrente

function passOf(user) {
    return user === 'admin' && state.adminNew ? NEW_PASS : SEED_PASS;
}

function begin(id, title) {
    ct = id;
    results[id] = { title, checks: [], figures: [], notes: [], started_at: new Date().toISOString() };
    console.log(`\n=== ${id} — ${title} ===`);
}

function check(desc, ok, detail) {
    const item = { desc, ok: !!ok };
    if (detail !== undefined && detail !== null && detail !== '') item.detail = String(detail).slice(0, 400);
    results[ct].checks.push(item);
    console.log(`${ok ? '  [OK]    ' : '  [NAO OK]'} ${desc}${item.detail ? ' — ' + item.detail : ''}`);
    return !!ok;
}

function note(text) {
    results[ct].notes.push(text);
    console.log('  [nota] ' + text);
}

async function text() {
    return page.evaluate(() => document.body ? document.body.innerText : '');
}

async function has(...needles) {
    const t = await text();
    return needles.every((n) => t.includes(n));
}

async function expectText(desc, ...needles) {
    const t = await text();
    const missing = needles.filter((n) => !t.includes(n));
    return check(desc, missing.length === 0, missing.length ? 'faltou: ' + missing.join(' | ') : '');
}

async function expectNoText(desc, ...needles) {
    const t = await text();
    const found = needles.filter((n) => t.includes(n));
    return check(desc, found.length === 0, found.length ? 'apareceu: ' + found.join(' | ') : '');
}

// Sem diferenciar maiusculas: menu, cabecalhos de tabela e o alerta de producao sao exibidos em
// maiusculas por CSS (text-transform), e o innerText devolve o texto como exibido.
async function expectTextCI(desc, ...needles) {
    const t = (await text()).toLocaleLowerCase('pt-BR');
    const missing = needles.filter((n) => !t.includes(n.toLocaleLowerCase('pt-BR')));
    return check(desc, missing.length === 0, missing.length ? 'faltou: ' + missing.join(' | ') : '');
}

async function expectNoTextCI(desc, ...needles) {
    const t = (await text()).toLocaleLowerCase('pt-BR');
    const found = needles.filter((n) => t.includes(n.toLocaleLowerCase('pt-BR')));
    return check(desc, found.length === 0, found.length ? 'apareceu: ' + found.join(' | ') : '');
}

async function snap(caption, opts = {}) {
    const n = results[ct].figures.length + 1;
    if (opts.selector) {
        await page.evaluate((sel) => {
            const el = document.querySelector(sel);
            if (el) el.scrollIntoView({ behavior: 'instant', block: 'center' });
        }, opts.selector);
        await sleep(300);
    }
    const file = `${ct}_${n}.png`;
    await page.screenshot({ path: path.join(OUT_DIR, file), fullPage: !!opts.full });
    results[ct].figures.push({ n, file, caption, url: page.url().replace(BASE_URL, ''), at: new Date().toISOString() });
    saveResults();
    console.log(`  [fig] ${caption} -> ${file}`);
}

async function go(p) {
    // O detalhe do ticket se recarrega sozinho quando a situacao muda; uma navegacao interrompida e repetida.
    for (let i = 0; i < 3; i++) {
        try {
            const resp = await page.goto(BASE_URL + p, { waitUntil: 'networkidle0' });
            return resp ? resp.status() : 0;
        } catch (err) {
            if (!String(err).includes('ERR_ABORTED') || i === 2) throw err;
            await sleep(1500);
        }
    }
    return 0;
}

async function clearCookies() {
    const client = await page.target().createCDPSession();
    await client.send('Network.clearBrowserCookies');
}

async function login(user, pass) {
    await clearCookies();
    await go('/default/login');
    await page.$eval('#field-login', (e) => { e.value = ''; });
    await page.type('#field-login', user);
    await page.type('#field-password', pass === undefined ? passOf(user) : pass);
    await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }), page.click('form button[type="submit"]')]);
    return !page.url().includes('/default/login');
}

async function setViewport(kind) {
    await page.emulateMediaFeatures([{ name: 'prefers-color-scheme', value: kind === 'dark' ? 'dark' : 'light' }]);
    if (kind === 'mobile') {
        await page.setViewport({ width: 360, height: 780, isMobile: true, hasTouch: true });
    } else {
        await page.setViewport({ width: 1280, height: 900 });
    }
}

// Clica no primeiro elemento visivel (seletor) cujo texto contem `label`.
async function clickText(selector, label, opts = {}) {
    const handles = await page.$$(selector);
    for (const h of handles) {
        const ok = await h.evaluate((e, l) => {
            const r = e.getBoundingClientRect();
            return e.innerText && e.innerText.includes(l) && r.width > 0 && r.height > 0;
        }, label);
        if (ok) {
            if (opts.navigate) {
                await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }), h.click()]);
            } else {
                await h.click();
                await sleep(opts.wait || 600);
            }
            return true;
        }
    }
    return false;
}

// Botao de submit visivel dentro do modal aberto.
async function confirmModal() {
    const btns = await page.$$('.modal button[type="submit"]');
    for (const b of btns) {
        const visible = await b.evaluate((e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; });
        if (visible) {
            await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }), b.click()]);
            return true;
        }
    }
    return false;
}

async function fill(selector, value) {
    await page.$eval(selector, (e, v) => {
        if (e.tagName === 'SELECT') {
            e.value = v;
        } else {
            e.value = v;
        }
        e.dispatchEvent(new Event('input', { bubbles: true }));
        e.dispatchEvent(new Event('change', { bubbles: true }));
    }, value);
}

// Envia o formulario cujo action contem `actionPart`, pelo botao de submit dele (como o usuario).
async function submit(actionPart) {
    const form = await page.$(`form[action*="${actionPart}"]`);
    if (!form) return false;
    const btn = await form.$('button[type="submit"]:not([formaction])');
    await Promise.all([
        page.waitForNavigation({ waitUntil: 'networkidle0' }),
        btn ? btn.click() : form.evaluate((f) => f.requestSubmit()),
    ]);
    return true;
}

function ticketFromUrl() {
    const m = page.url().match(/\/tickets\/detail\/(\d+)/);
    return m ? parseInt(m[1], 10) : null;
}

// Clica no botao "Rodar script" do cartao do script em Rodar um script e escolhe o ambiente na etapa 2
// do disparo (com um so ambiente, o disparo ja abre na etapa 3). O cartao nao lista mais os ambientes
// (README §5.8); devolve false se o script ou o ambiente nao estao disponiveis para o usuario.
async function clickRunOnCard(scriptName, env) {
    await clickText('button[data-action="expandAll"]', 'Expandir tudo');
    const handle = await page.evaluateHandle((n) => {
        const card = Array.from(document.querySelectorAll('li.sss-card-routine'))
            .find((li) => (li.querySelector('h3') || {}).innerText === n);
        return card ? Array.from(card.querySelectorAll('a')).find((a) =>
            a.innerText.trim() === 'Rodar script' && a.offsetParent !== null) || null : null;
    }, scriptName);
    const el = handle.asElement();
    if (!el) return false;
    await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }), el.click()]);
    // Etapa 3 ja aberta (um so ambiente): o ambiente escolhido vem no campo oculto do formulario.
    const chosen = await page.$eval('input[type="hidden"][name="environment"]', (i) => i.value).catch(() => null);
    if (chosen !== null) return chosen === env;
    const choice = await page.evaluateHandle((e) => Array.from(document.querySelectorAll('a.sss-choice'))
        .find((a) => new URL(a.href).searchParams.get('environment') === e) || null, env);
    const opt = choice.asElement();
    if (!opt) return false;
    await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }), opt.click()]);
    return true;
}

// Disparo pelos cartoes de Rodar um script (escolha do script e do ambiente) e confirmacao no modal;
// devolve o id do ticket criado.
async function createTicket(scriptName, env, answers, opts = {}) {
    await go('/tickets/catalog');
    const okCard = await clickRunOnCard(scriptName, env);
    if (!okCard) return null;
    for (const [code, value] of Object.entries(answers)) {
        await fill(`[name="p_${code}"]`, value);
    }
    if (opts.priority) await fill('#field-priority', String(opts.priority));
    if (opts.scheduledAt) await fill('#field-scheduled_at', opts.scheduledAt);
    await clickText('[data-component="ticketTrigger"] [data-action="open"]', 'Criar ticket', { wait: 1500 });
    if (opts.beforeConfirm) await opts.beforeConfirm();
    if (opts.afterCreate === 'list') {
        await clickText('.modal button[type="submit"]', 'Criar e ir para a lista', { navigate: true });
    } else {
        await confirmModal();
    }
    const byUrl = ticketFromUrl();
    if (byUrl) return byUrl;
    const body = await text();
    const m = body.match(/Ticket #(\d+) criado com sucesso/);
    return m ? m[1] : null;
}

async function ticketStatus(id) {
    await go(`/tickets/detail/${id}`);
    return text();
}

// Situacao do ticket lida so do selo do visualizador de log ([data-ref="badgeLabel"]). O texto da
// pagina inteira nao serve: a barra de etapas sempre tem "Rodando" (Pedido criado > Na fila > Rodando >
// Terminou), e um ticket ainda na fila passava por rodando (achado na rodada 5 de 24/10).
async function ticketState(id) {
    await go(`/tickets/detail/${id}`);
    return page.$eval('[data-ref="badgeLabel"]', (e) => e.textContent.trim()).catch(() => '');
}

async function waitStatus(id, labels, timeoutS) {
    const end = Date.now() + timeoutS * 1000;
    let t = '';
    while (Date.now() < end) {
        t = await ticketState(id);
        if (labels.includes(t)) return t;
        await sleep(3000);
    }
    return t;
}

// ---------------------------------------------------------------------------------------------
// Massa: tickets reais criados pelas telas e executados pelo agente do DEV (AGENT_ID). Arquivos de entrada:
// tools/gerar_massa.py, em var/shared/homolog_massa (Fase 2).
// ---------------------------------------------------------------------------------------------
const FILE_CLIENTES = path.join(MASSA_DIR, 'gfpreprod', 'contar_linhas_arquivo', 'clientes_20261022.txt');
const FILE_NOTAS = path.join(MASSA_DIR, 'clone6', 'contar_linhas_arquivo', 'notas_20261022.txt');
const FILE_EXTRATO = path.join(MASSA_DIR, 'clone2', 'gerar_hash_arquivo', 'extrato_20261022.csv');
const DIR_LOTE = path.join(MASSA_DIR, 'gfpreprod', 'zipar_arquivos', 'lote_20261022');
const FILE_INEXISTENTE = path.join(MASSA_DIR, 'gfpreprod', 'contar_linhas_arquivo', 'arquivo_que_nao_existe.txt');

// ---------------------------------------------------------------------------------------------
// Massa propria do roteiro (decisao 3.a + Fase 2): o seed so tem os perfis ADMINISTRADOR, OPERADOR e
// CONSULTA (usuarios admin, op.prod e consulta). Os casos de escopo restrito usam um perfil e um usuario criados
// pela tela, pelo admin, no caso PREPARO, com as 5 funcionalidades de operacao da Fase 2, os ambientes CLONE6,
// CLONE7 e GFPREPROD (CLONE1 e CLONE2 fora) e os scripts do seed (os mesmos do OPERADOR).
// ---------------------------------------------------------------------------------------------
const PRF_RESTRITO = 'HOMOLOG_RESTRITO';
const USR_RESTRITO = 'homolog.restrito';
const RESTRITO_FUNCS = ['EXEC_SCRIPT', 'VIEW_LOGS', 'CANCEL_TICKET', 'DOWNLOAD_OUTPUT', 'UPLOAD_ACCESS'];
const RESTRITO_ENVS = ['CLONE6', 'CLONE7', 'GFPREPROD'];
const SEED_SCRIPTS = [
    'zipar_arquivos', 'descompactar_zip', 'quebrar_arquivo', 'juntar_arquivos',
    'converter_encoding', 'substituir_texto', 'remover_duplicadas', 'gerar_hash_arquivo',
    'compactar_targz', 'descompactar_targz', 'contar_linhas_arquivo', 'filtrar_linhas',
    'ordenar_arquivo', 'limpar_linhas_vazias',
];

// Id do perfil restrito (do state.json ou da lista filtrada, para repetir um caso sem o PREPARO na mesma pasta).
async function restritoProfileId() {
    if (state.restrito && state.restrito.profile) return state.restrito.profile;
    return idFromList(`/admin_profiles/index?name=${PRF_RESTRITO}`, PRF_RESTRITO, '/admin_profiles/form/');
}

// Rotulos marcados numa aba da matriz do perfil (funcs: codigo; ambs: ambiente; scrs: nome do script).
async function matrixChecked(profileId, dim) {
    await go(`/admin_profiles/matrix/${profileId}`);
    return page.$$eval(`input[name="${dim}"]`, (boxes) => boxes.filter((b) => b.checked).map((b) => {
        const l = document.querySelector(`label[for="${b.id}"] .sss-mono`);
        return l ? l.innerText.trim() : '';
    }));
}

// Deixa a matriz do perfil exatamente com os rotulos pedidos ({funcs, ambs, scrs}) e salva, como o usuario;
// devolve quantas caixas mudaram (0: nada a salvar).
async function setMatrix(profileId, wanted) {
    await go(`/admin_profiles/matrix/${profileId}`);
    const changed = await page.evaluate((w) => {
        let n = 0;
        for (const dim of Object.keys(w)) {
            for (const b of document.querySelectorAll(`input[name="${dim}"]`)) {
                const l = document.querySelector(`label[for="${b.id}"] .sss-mono`);
                const want = w[dim].includes(l ? l.innerText.trim() : '');
                if (b.checked !== want) { b.checked = want; n++; }
            }
        }
        return n;
    }, wanted);
    if (changed) {
        await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
            page.$eval('form[action*="save_matrix"]', (f) => f.submit())]);
    }
    return changed;
}

// Botao visivel com o texto exato (ex.: Desativar, Reativar), sem clicar.
async function hasButton(label) {
    return page.$$eval('button', (bs, l) => bs.some((b) => b.innerText.trim() === l &&
        b.getBoundingClientRect().width > 0), label);
}

const sameSet = (a, b) => a.length === b.length && a.every((x) => b.includes(x));

const CTS = {};

CTS['PREPARO'] = async () => {
    begin('PREPARO', 'Preparação: perfil restrito e usuário de teste da homologação (massa própria, pela tela)');
    await login('admin');
    // Perfil restrito: inclui ou reaproveita (reativa) o da rodada anterior
    let prf = await idFromList(`/admin_profiles/index?name=${PRF_RESTRITO}`, PRF_RESTRITO, '/admin_profiles/form/');
    if (!prf) {
        await go('/admin_profiles/form');
        await fill('#field-name', PRF_RESTRITO);
        await fill('#field-description', 'Perfil restrito da homologação (massa própria do roteiro)');
        await submit('/admin_profiles/save');
        await expectText(`Perfil ${PRF_RESTRITO} incluído pela tela`, 'Perfil incluído. Agora marque o que ele pode fazer.');
        prf = await idFromList(`/admin_profiles/index?name=${PRF_RESTRITO}`, PRF_RESTRITO, '/admin_profiles/form/');
    } else {
        await go(`/admin_profiles/form/${prf}`);
        if (await hasButton('Reativar')) {
            await clickText('button', 'Reativar');
            await confirmModal();
            note(`Perfil ${PRF_RESTRITO} de rodada anterior reativado pela tela.`);
        }
        note(`Perfil ${PRF_RESTRITO} já cadastrado (rodada anterior): reaproveitado, com a matriz devolvida ao escopo abaixo.`);
    }
    check(`Perfil ${PRF_RESTRITO} cadastrado`, !!prf, prf ? '#' + prf : 'não encontrado');
    if (!prf) return;
    await go(`/admin_profiles/form/${prf}`);
    check(`${PRF_RESTRITO} ativo e não administrativo`, (await hasButton('Desativar')) &&
        await page.$eval('#field-is_admin', (e) => !e.checked));
    // Escopo: 5 funcionalidades de operação (Fase 2), CLONE6, CLONE7 e GFPREPROD e os scripts do seed (os do OPERADOR)
    const opPrf = await idFromList('/admin_profiles/index?name=OPERADOR', 'OPERADOR', '/admin_profiles/form/');
    const scripts = opPrf ? await matrixChecked(opPrf, 'scrs') : [];
    check('Scripts do seed lidos da matriz do OPERADOR (os 14 utilitários presentes)',
        SEED_SCRIPTS.every((s) => scripts.includes(s)), scripts.length + ' script(s): ' + scripts.join(', '));
    const mudou = await setMatrix(prf, { funcs: RESTRITO_FUNCS, ambs: RESTRITO_ENVS, scrs: scripts });
    if (mudou) await expectText(`Matriz do ${PRF_RESTRITO} salva pela tela`, 'Permissões salvas:');
    const funcs = await matrixChecked(prf, 'funcs');
    const ambs = await matrixChecked(prf, 'ambs');
    const scrs = await matrixChecked(prf, 'scrs');
    check(`${PRF_RESTRITO}: as 5 funcionalidades de operação (Fase 2), sem as de administração`, sameSet(funcs, RESTRITO_FUNCS), funcs.join(', '));
    check(`${PRF_RESTRITO}: ambientes CLONE6, CLONE7 e GFPREPROD (CLONE1 e CLONE2 fora)`, sameSet(ambs, RESTRITO_ENVS), ambs.join(', '));
    check(`${PRF_RESTRITO}: os mesmos scripts do OPERADOR`, scripts.length > 0 && sameSet(scrs, scripts), scrs.length + ' script(s)');
    await go(`/admin_profiles/matrix/${prf}`);
    await clickText('button[data-tab]', 'Ambientes');
    await snap(`Matriz do perfil restrito ${PRF_RESTRITO} (aba Ambientes)`);
    // Usuário de teste: inclui ou reaproveita (reativa, devolve o perfil e redefine a senha inicial documentada)
    let usr = await idFromList(`/admin_users/index?login=${USR_RESTRITO}`, USR_RESTRITO, '/admin_users/form/');
    if (!usr) {
        await go('/admin_users/form');
        await fill('#field-login', USR_RESTRITO);
        await fill('#field-name', 'Usuário restrito da homologação');
        await fill('#field-profile_id', String(prf));
        await fill('#field-password', SEED_PASS);
        await fill('#field-confirmation', SEED_PASS);
        await submit('/admin_users/save');
        await expectText(`Usuário ${USR_RESTRITO} incluído pela tela`, 'Usuário salvo com sucesso.');
        usr = await idFromList(`/admin_users/index?login=${USR_RESTRITO}`, USR_RESTRITO, '/admin_users/form/');
    } else {
        await go(`/admin_users/form/${usr}`);
        if (await hasButton('Reativar')) {
            await clickText('button', 'Reativar');
            await confirmModal();
            note(`Usuário ${USR_RESTRITO} de rodada anterior reativado pela tela.`);
        }
        await go(`/admin_users/form/${usr}`);
        if ((await page.$eval('#field-profile_id', (e) => e.value)) !== String(prf)) {
            await fill('#field-profile_id', String(prf));
            await submit('/admin_users/save');
            await expectText(`Usuário ${USR_RESTRITO} devolvido ao perfil ${PRF_RESTRITO}`, 'Usuário salvo com sucesso.');
            await go(`/admin_users/form/${usr}`);
        }
        await fill('#field-password', SEED_PASS);
        await fill('#field-confirmation', SEED_PASS);
        await clickText('button', 'Redefinir senha');
        await confirmModal();
        await expectText(`Senha do ${USR_RESTRITO} redefinida para a senha inicial documentada (tentativas e bloqueio zerados)`,
            'Senha redefinida. Tentativas e bloqueio foram zerados.');
        note(`Usuário ${USR_RESTRITO} já cadastrado (rodada anterior): reaproveitado.`);
    }
    check(`Usuário ${USR_RESTRITO} cadastrado`, !!usr, usr ? '#' + usr : 'não encontrado');
    state.restrito = { profile: prf, user: usr };
    saveState();
    await go(`/admin_users/index?login=${USR_RESTRITO}`);
    await expectText(`${USR_RESTRITO} no perfil ${PRF_RESTRITO}`, USR_RESTRITO, PRF_RESTRITO);
    await snap(`Usuário de teste ${USR_RESTRITO} no perfil restrito`);
    check(`${USR_RESTRITO} entra com a senha inicial documentada`, await login(USR_RESTRITO));
    await expectNoTextCI(`${USR_RESTRITO}: sem Administração`, 'Administração');
    await login('admin');
};

CTS['CT-01'] = async () => {
    begin('CT-01', 'Login, sessão e troca de senha');
    await clearCookies();
    await go('/');
    check('Endereço raiz redireciona para Entrar', page.url().includes('/default/login'), page.url().replace(BASE_URL, ''));
    if (INSTALL_TYPE === 'DEV') {
        await expectText('Faixa amarela do ambiente DEV no topo', 'AMBIENTE DEV');
    } else {
        await expectNoText(`Sem faixa de ambiente no ${INSTALL_TYPE}`, 'AMBIENTE DEV', 'não produtivos');
        await expectText(`Rodapé com o ambiente ${INSTALL_TYPE}`, `Ambiente ${INSTALL_TYPE}`);
    }
    await snap('Tela de login');
    const okFalha = !(await login(USR_RESTRITO, 'senha-incorreta-homolog'));
    check('Senha incorreta não entra', okFalha);
    await expectText('Mensagem genérica, sem dizer se o erro foi no login ou na senha',
        'Usuário ou senha incorretos.', 'Confira o que digitou e tente de novo.');
    await snap('Mensagem após senha incorreta');
    const okEspacos = await login(`  ${USR_RESTRITO}  `, SEED_PASS);
    check('Login com espaços em volta entra (o login é limpo antes da validação)', okEspacos, page.url().replace(BASE_URL, ''));

    await login('admin');
    await go('/default/my_password');
    await fill('#field-current_password', passOf('admin'));
    await fill('#field-new_password', NEW_PASS);
    await fill('#field-confirmation', NEW_PASS + 'x');
    await submit('/default/my_password');
    await expectText('Confirmação divergente: campo destacado com mensagem em português',
        'A confirmação não confere com a nova senha.');
    check('Confirmação divergente marca o campo como inválido',
        await page.$('#field-confirmation.is-invalid') !== null);
    await snap('Tela Minha senha com a confirmação divergente');
    await fill('#field-current_password', passOf('admin'));
    await fill('#field-new_password', NEW_PASS);
    await fill('#field-confirmation', NEW_PASS);
    await submit('/default/my_password');
    const trocou = await has('Senha alterada com sucesso.');
    check('Troca válida: mensagem de sucesso e a sessão continua ativa',
        trocou && !page.url().includes('/default/login'), page.url().replace(BASE_URL, ''));
    if (trocou) { state.adminNew = true; saveState(); }
    note(ADMIN_STARTS_NEW
        ? 'O admin já usava a senha escolhida pelo responsável pela homologação (rodada anterior no mesmo banco); a troca válida repetiu essa senha (os demais usuários continuam com a senha inicial).'
        : 'A senha do admin passou a ser a senha escolhida pelo responsável pela homologação (os demais usuários continuam com a senha inicial).');
    const st405 = await page.evaluate(async (u) => (await fetch(u, { method: 'GET', credentials: 'same-origin' })).status,
        BASE_URL + '/default/logout');
    check('GET em /default/logout não faz logout (405)', st405 === 405, 'status ' + st405);
    await clickText('form[action*="/default/logout"] button', 'Sair', { navigate: true });
    await expectText('Sair volta ao login com "Você saiu do sistema."', 'Você saiu do sistema.');
    check('Depois de Sair a página é a de login', page.url().includes('/default/login'));
    const okNova = await login('admin');
    check('admin entra com a senha nova', okNova);
};

CTS['CT-02'] = async () => {
    begin('CT-02', 'Painel inicial por perfil');
    await login('admin');
    await go('/default/index');
    await expectText('admin: cartões de tickets 24 h, meus tickets, agendamentos e saúde dos agentes',
        'Tickets nas últimas 24 horas', 'Meus últimos tickets', 'Próximos agendamentos', 'Saúde dos agentes');
    await expectTextCI('admin: menu com Rodar um script, Tickets, Agenda, Agentes e Administração',
        'Rodar um script', 'Tickets', 'Agenda', 'Agentes', 'Administração');
    await expectNoText('Painel sem atalho de disparo e sem o menu repetido (CR-017b)', 'Disparar script', 'Escolha uma das funcionalidades');
    check('Painel inicial do admin exibe atalhos rápidos conforme RBAC',
        await page.$('[aria-label="Atalhos rápidos"] a[href*="/tickets/catalog"]') !== null &&
        await page.$('[aria-label="Atalhos rápidos"] a[href*="/tickets/index"]') !== null &&
        await page.$('[aria-label="Atalhos rápidos"] a[href*="/upload/index"]') !== null);
    await snap('Painel inicial do admin', { full: true });
    await login('op.prod');
    await go('/default/index');
    await expectText('op.prod: Rodar um script no menu, tickets 24 h e meus tickets', 'Rodar um script', 'Tickets nas últimas 24 horas', 'Meus últimos tickets');
    await expectNoTextCI('op.prod: sem agendamentos, agentes e Administração', 'Próximos agendamentos', 'Saúde dos agentes', 'Administração');
    await snap('Painel inicial do op.prod');
    await login(USR_RESTRITO);
    await go('/default/index');
    await expectText(`${USR_RESTRITO}: Rodar um script no menu, tickets 24 h e meus tickets`, 'Rodar um script', 'Tickets nas últimas 24 horas', 'Meus últimos tickets');
    await expectNoTextCI(`${USR_RESTRITO}: sem Administração`, 'Administração');
    await snap(`Painel inicial do ${USR_RESTRITO}`);
    await login('consulta');
    await go('/default/index');
    await expectText('consulta: tickets 24 h e meus tickets', 'Tickets nas últimas 24 horas', 'Meus últimos tickets');
    await expectNoText('consulta: sem Rodar um script', 'Rodar um script', 'Disparar script');
    await snap('Painel inicial do consulta');
};

CTS['CT-03'] = async () => {
    begin('CT-03', 'O que eu posso fazer');
    await login(USR_RESTRITO);
    await go('/default/permissions');
    await expectText('Quadros do perfil e a frase de mais acesso',
        'Precisa de mais acesso? Fale com o administrador do sistema.');
    await expectText(`${USR_RESTRITO}: ambientes do perfil (CLONE6, CLONE7 e GFPREPROD)`, 'CLONE6', 'CLONE7', 'GFPREPROD');
    await expectNoText(`${USR_RESTRITO}: CLONE1 e CLONE2 (fora do perfil) não aparecem`, 'CLONE1', 'CLONE2');
    await expectText('Telas com os nomes do menu: Rodar Scripts e Consultar Tickets (CR-018b)', 'Rodar Scripts', 'Consultar Tickets');
    await expectText('Scripts que posso rodar: só a contagem e o link para os cartões (CR-018b)',
        'Você pode rodar', 'script(s)', 'Abrir Rodar um script');
    await expectNoText('Sem os botões Rodar em… que repetiam os cartões (CR-018b)', 'Rodar em GFPREPROD', 'Rodar em CLONE6');
    await snap(`O que eu posso fazer (${USR_RESTRITO})`, { full: true });
    const okAbrir = await clickText('a', 'Abrir Rodar um script', { navigate: true });
    check('Abrir Rodar um script leva aos cartões', okAbrir && page.url().includes('/tickets/catalog'),
        page.url().replace(BASE_URL, ''));
    await login('consulta');
    await go('/default/permissions');
    await expectText('consulta: ainda não pode rodar scripts', 'Você ainda não pode rodar scripts.');
    await expectNoText('consulta: sem o nome antigo Disparar Scripts', 'Disparar Scripts');
    await login('admin');
    await go('/default/permissions');
    await expectText('admin: frase de administrador', 'administrador');
};

CTS['CT-04'] = async () => {
    begin('CT-04', 'Rodar um script (cartões) e histórico do script');
    await login(USR_RESTRITO);
    await go('/tickets/catalog');
    await clickText('button[data-action="expandAll"]', 'Expandir tudo');
    await expectText('Cartões com perguntas, última execução e botões', 'Rodar um script', 'Perguntas que faz', 'Última execução', 'Ver histórico');
    await expectNoText(`${USR_RESTRITO} (sem Regras de Agendamento): sem o botão Agendar`, 'Agendar');
    const totalRestrito = await page.$$eval('li.sss-card-routine', (as) => as.length);
    await page.type('#search-routine', 'hash');
    await sleep(500);
    const visiveis = await page.$$eval('li.sss-card-routine', (as) => as.filter((a) => a.offsetParent !== null).map((a) => a.innerText.split('\n')[0]));
    check('A busca filtra na hora', visiveis.length > 0 && visiveis.length < totalRestrito, visiveis.join(', '));
    await page.$eval('input[type="search"]', (e) => { e.value = 'xyz-nao-existe'; e.dispatchEvent(new Event('input', { bubbles: true })); });
    await sleep(500);
    await expectText('Sem resultado: "Nenhuma rotina corresponde à busca."', 'Nenhuma rotina corresponde à busca.');
    await page.$eval('input[type="search"]', (e) => { e.value = ''; e.dispatchEvent(new Event('input', { bubbles: true })); });
    await sleep(400);
    await snap(`Rodar um script (${USR_RESTRITO})`, { full: true });
    await login('admin');
    await go('/tickets/catalog');
    const totalAdmin = await page.$$eval('li.sss-card-routine', (as) => as.length);
    const agendar = await page.$$eval('li.sss-card-routine a', (as) => as.filter((a) => a.innerText.trim() === 'Agendar').length);
    check('admin: botão Agendar em cada cartão (CR-017c)', agendar === totalAdmin && agendar >= SEED_SCRIPTS.length,
        `${agendar}/${totalAdmin} botão(ões)`);
    const sid = state.scripts && state.scripts.contar_linhas_arquivo;
    if (sid) {
        await go(`/tickets/history/${sid}`);
        await expectText('Histórico: resumo, gráfico de 30 dias e números', 'Pedidos por dia', 'Deram certo', 'Deram erro');
        await snap('Histórico do contar_linhas_arquivo', { full: true });
    } else {
        check('Histórico do script (id do script conhecido)', false, 'execute a preparação da massa antes');
    }
    await login('consulta');
    const st = await go('/tickets/catalog');
    await expectText('consulta: acesso negado (403)', 'Você não tem permissão para abrir esta página.', '403');
    check('Status HTTP 403', st === 403, 'status ' + st);
};

CTS['MASSA'] = async () => {
    begin('MASSA', 'Preparação da massa: tickets reais criados pelas telas e executados pelo agente');
    await login('admin');
    await go('/tickets/catalog');
    state.scripts = await page.$$eval('li.sss-card-routine', (cards) => {
        const m = {};
        for (const c of cards) {
            const a = c.querySelector('a[href*="/tickets/history/"]');
            const id = a && (a.getAttribute('href').match(/history\/(\d+)/) || [])[1];
            const name = (c.querySelector('h3') || {}).innerText;
            if (id && name) m[name.trim()] = parseInt(id, 10);
        }
        return m;
    });
    saveState();
    check('Scripts do seed nos cartões de Rodar um script do admin',
        SEED_SCRIPTS.every((s) => !!state.scripts[s]),
        Object.keys(state.scripts).length + ' script(s): ' + Object.keys(state.scripts).join(', '));
    const plano = [
        ['ok_hml', USR_RESTRITO, 'contar_linhas_arquivo', 'GFPREPROD', { caminho_arquivo: FILE_CLIENTES }],
        ['erro_hml', USR_RESTRITO, 'contar_linhas_arquivo', 'GFPREPROD', { caminho_arquivo: FILE_INEXISTENTE }],
        ['ok_clone6', USR_RESTRITO, 'contar_linhas_arquivo', 'CLONE6', { caminho_arquivo: FILE_NOTAS }],
        ['ok_prod', 'op.prod', 'gerar_hash_arquivo', 'CLONE2', { arq_origem: FILE_EXTRATO }],
        ['ok_admin', 'admin', 'gerar_hash_arquivo', 'CLONE2', { arq_origem: FILE_EXTRATO }],
    ];
    for (const [key, user, script, env, answers] of plano) {
        await login(user);
        const id = await createTicket(script, env, answers);
        state.tickets[key] = id;
        saveState();
        check(`Ticket ${key} criado por ${user} (${script} em ${env})`, !!id, id ? '#' + id : page.url().replace(BASE_URL, ''));
    }
    await login('admin');
    for (const [key] of plano) {
        const id = state.tickets[key];
        if (!id) continue;
        const t = await waitStatus(id, ['Deu certo', 'Deu erro', 'Cancelado'], 120);
        const sit = ['Deu certo', 'Deu erro', 'Cancelado'].find((l) => t.includes(l)) || 'sem final';
        state.tickets[key + '_status'] = sit;
        check(`Ticket #${id} (${key}) executado pelo agente: ${sit}`, key.startsWith('erro') ? sit === 'Deu erro' : sit === 'Deu certo');
    }
    saveState();
};

function localIso(offsetMin) {
    const d = new Date(Date.now() + offsetMin * 60000);
    const p = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}

// Ticket longo (compactacao de 3 GB de texto, nivel 9: cerca de 4 minutos) para as telas de "Rodando" e o cancelamento em execucao.
async function startLongTicket(key) {
    await login('admin');
    const destino = path.join(MASSA_DIR, 'gfpreprod', 'zipar_arquivos', 'saida', `lote_${RUN_DATE}_${key}.zip`);
    const id = await createTicket('zipar_arquivos', 'GFPREPROD',
        { arq_origem: DIR_LOTE, arq_destino: destino, nivel_compressao: '9' });
    state.tickets[key] = id;
    saveState();
    const t = await waitStatus(id, ['Rodando'], 90);
    check(`Ticket longo #${id} (zipar_arquivos, 3 GB de texto, nível 9) rodando no agente`, t.includes('Rodando'));
    return id;
}

CTS['CT-05'] = async () => {
    begin('CT-05', 'Disparo de script (criação de ticket)');
    await login('op.prod');
    await go('/tickets/new');
    check('Disparo sem script abre Rodar um script, onde o script é escolhido (CR-017b)', page.url().includes('/tickets/catalog'),
        page.url().replace(BASE_URL, ''));
    const nomes = await page.$$eval('li.sss-card-routine h3', (hs) => hs.map((h) => h.innerText.trim()));
    check('Etapa 1: scripts ativos autorizados ao perfil e homologados (os 14 utilitários presentes)',
        SEED_SCRIPTS.every((s) => nomes.includes(s)), nomes.length + ' script(s): ' + nomes.join(', '));
    await snap('Etapa 1: escolha do script nos cartões', { full: true });
    await go(`/tickets/new?script_id=${state.scripts.gerar_hash_arquivo}`);
    const envs = await page.$$eval('a.sss-choice', (as) => as.map((a) => a.innerText.trim().split('\n')[0].trim()));
    check('Etapa 2: ambientes ativos do perfil em que o script está homologado, com o selo Produção', envs.length === 5 &&
        envs.every((e) => e.includes('Produção')), envs.join(', '));
    await snap('Etapa 2: escolha do ambiente');
    await clickText('a.sss-choice', 'CLONE2', { navigate: true });
    await fill('[name="p_arq_origem"]', FILE_EXTRATO);
    const prios = await page.$$eval('#field-priority option', (os) => os.map((o) => o.value));
    check('A lista de prioridades do op.prod começa em 2 (a 1 é só de administradores)', prios[0] === '2' && !prios.includes('1'), prios.join(','));
    await expectText('Ajuda da prioridade com o envelhecimento da fila', 'quem espera mais sobe de prioridade');
    await expectNoText('Sem o botão Pré-visualizar comando: o comando fica no modal (CR-017b)', 'Pré-visualizar comando');
    await snap('Etapa 3: questionário', { full: true });
    await clickText('[data-component="ticketTrigger"] [data-action="open"]', 'Criar ticket', { wait: 1500 });
    await expectText('Confirmação com a frase-resumo e o comando que será executado, com o arquivo do script (relativo, CR-023)',
        'Vamos rodar', 'gerar_hash_arquivo', 'CLONE2', 'Comando que será executado',
        'utilitarios/gerar_hash_arquivo.py');
    await expectTextCI('Ambiente de produção: alerta na confirmação (CR-017a)', 'Ambiente de produção');
    check('Ambiente de produção: botão principal Criar e ver detalhe em vermelho',
        await page.$('.modal .btn-danger[type="submit"][value="detail"]') !== null);
    check('Disparo imediato: modal oferece escolha entre Criar e ver detalhe e Criar e ir para a lista',
        await page.$('.modal button[type="submit"][value="detail"]') !== null &&
        await page.$('.modal button[type="submit"][value="list"]') !== null);
    await snap('Confirmação do disparo, com o resumo e o alerta de produção');
    await confirmModal();
    const id = ticketFromUrl();
    state.tickets.ct05 = id;
    saveState();
    await expectText('Mensagem "Ticket #N criado com sucesso."', `Ticket #${id} criado com sucesso.`);
    await expectText('Detalhe com o que aconteceu, as etapas e o arquivo do script',
        'O que aconteceu', 'Pedido criado', 'Na fila', 'utilitarios/gerar_hash_arquivo.py',
        'relativo à pasta base do agente');
    check('Detalhe mostra O que fazer agora (ou Deu certo se o agente já concluiu)',
        (await has('O que fazer agora')) || (await has('Deu certo')));
    await snap('Ticket criado (detalhe)', { full: true });
    const fim = await waitStatus(id, ['Deu certo', 'Deu erro'], 120);
    check(`Ticket #${id} executado pelo agente real até o fim`, fim.includes('Deu certo'));
    await go(`/tickets/new?script_id=${state.scripts.gerar_hash_arquivo}&environment=CLONE2`);
    await clickText('a', 'última execução', { navigate: true });
    await expectText('Aviso de respostas carregadas da última execução', 'Carregamos as respostas da sua última execução.');
    const valor = await page.$eval('[name="p_arq_origem"]', (e) => e.value);
    check('Campos preenchidos com as respostas do ticket anterior', valor === FILE_EXTRATO, valor);
    check('Nada é criado até confirmar (a página continua no disparo)', page.url().includes('/tickets/new'));
    await snap('Questionário preenchido com a última execução', { full: true });
};

CTS['CT-06'] = async () => {
    begin('CT-06', 'Lista de tickets, filtros e escopo');
    await startLongTicket('longo1');
    await login('admin');
    await go('/tickets/index');
    await expectText('admin vê tickets de vários ambientes', 'GFPREPROD', 'CLONE2', 'CLONE6');
    await expectTextCI('Coluna Situação no lugar de Status (CR-018b)', 'Situação');
    check('admin (vê logins): filtro Solicitante (login) presente (CR-018a)', await page.$('[name="requested_by"]') !== null);
    await expectText('Ticket com erro: motivo em nome simples na lista (CR-018b)', 'O script avisou que algo deu errado');
    await expectNoText('Sem o código técnico do motivo na lista', 'EXIT_ERROR');
    await snap('Lista de tickets (admin)', { full: true });
    await go('/tickets/index?status=RUNNING');
    const linhas = await page.$$eval('table tbody tr', (trs) => trs.map((t) => t.innerText));
    check('Filtro pela situação Rodando mostra só tickets rodando', linhas.length > 0 && linhas.every((l) => l.includes('Rodando')),
        linhas.length + ' linha(s)');
    await snap('Filtro pela situação Rodando');
    await go('/tickets/index');
    const refreshOpts = await page.$$eval('#auto-refresh option', (os) => os.map((o) => o.value));
    check('Combo de atualização automática oferece 0, 3, 5, 10, 30, 60, 120 e 180 segundos',
        JSON.stringify(refreshOpts) === JSON.stringify(['0', '3', '5', '10', '30', '60', '120', '180']),
        refreshOpts.join(','));
    await expectText('Atualização automática inicia desligada com selo Desligada', 'Desligada');
    await page.select('#auto-refresh', '3');
    await sleep(4000);
    await expectText('Atualização automática ligada (3 s): selo Ligada (3 s) e "Atualizada às HH:MM:SS"',
        'Ligada (3 s)', 'Atualizada às');
    await snap('Lista de tickets com atualização automática ligada (3 s)');
    await clickText('[data-action="refreshNow"]', 'Atualizar agora', { wait: 1000 });
    await expectText('Botão Atualizar agora atualiza a lista sem erro', 'Atualizada às');
    await page.select('#auto-refresh', '0');
    await sleep(300);
    await expectText('Voltar para Não atualizar desliga com selo Desligada', 'Desligada');
    // Disparo imediato escolhendo "Criar e ir para a lista" redireciona para /tickets/index
    const idLista = await createTicket('contar_linhas_arquivo', 'GFPREPROD',
        { caminho_arquivo: FILE_CLIENTES }, { afterCreate: 'list' });
    check('Disparo imediato com "Criar e ir para a lista" redireciona para /tickets/index',
        !!idLista && page.url().includes('/tickets/index'), page.url().replace(BASE_URL, ''));
    await expectText('Flash de criação exibido na listagem geral', `Ticket #${idLista} criado com sucesso.`);
    await login(USR_RESTRITO);
    await go('/tickets/index');
    await expectNoText(`${USR_RESTRITO} não vê tickets de CLONE1 e CLONE2`, 'CLONE2', 'CLONE1');
    await snap(`Lista de tickets do ${USR_RESTRITO}: só os ambientes do perfil`, { full: true });
    // CR-018a: filtro por solicitante só para quem vê logins; o login alheio na URL é ignorado
    await login('consulta');
    await go('/tickets/index');
    check('consulta (vê "outra pessoa"): sem o filtro Solicitante', await page.$('[name="requested_by"]') === null);
    const semFiltro = await page.$$eval('table tbody tr', (trs) => trs.length);
    await go('/tickets/index?requested_by=op.prod');
    const comLogin = await page.$$eval('table tbody tr', (trs) => trs.length);
    check('consulta: requested_by=op.prod na URL é ignorado (mesma lista)', semFiltro > 0 && comLogin === semFiltro,
        `${semFiltro} linha(s) sem filtro, ${comLogin} com o login na URL`);
    await snap('Lista do consulta com o login alheio na URL (ignorado)', { full: true });
};

CTS['CT-07'] = async () => {
    begin('CT-07', 'Detalhe do ticket e visualizador de log');
    let longo = state.tickets.longo1;
    if (!longo || (await (async () => { await login('admin'); return ticketState(longo); })()) !== 'Rodando') {
        longo = await startLongTicket('longo1');
    }
    await login('admin');
    await go(`/tickets/detail/${longo}`);
    await expectText('Ticket rodando: frase "Está rodando agora. Começou há …" e as etapas', 'Está rodando agora. Começou há', 'Rodando');
    await expectText('Rodando: "Último sinal do servidor" no resumo (CR-017b)', 'Último sinal do servidor');
    await expectNoText('Sem a linha do tempo repetida (CR-017b)', 'Linha do tempo');
    await sleep(4000);
    await snap('Detalhe do ticket rodando, com log', { full: true });
    const dl = await page.$eval('a[download^="ticket_"]', (a) => a.getAttribute('download'));
    check('Baixar log baixa ticket_<id>.log', dl === `ticket_${longo}.log`, dl);
    note('Por padrão (python_isolated = false na tela Configurações), scripts Python rodam sem -I; ainda assim, sem flush explícito ou -u, a saída em arquivo fica em buffer até descarregar (no fim), enquanto scripts SH/BASH escrevem na hora.');
    // Exibicao segura: o caminho com marcacao HTML volta no log como texto
    await login(USR_RESTRITO);
    const xss = path.join(MASSA_DIR, 'gfpreprod', 'contar_linhas_arquivo', '<script>alert(1)</script> <b>negrito</b>.txt');
    const idx = await createTicket('contar_linhas_arquivo', 'GFPREPROD', { caminho_arquivo: xss });
    state.tickets.xss = idx;
    saveState();
    let dialog = false;
    page.once('dialog', async (d) => { dialog = true; await d.dismiss(); });
    await waitStatus(idx, ['Deu erro', 'Deu certo'], 120);
    await sleep(4000);
    await expectText('Marcação HTML do log aparece como texto', '<script>alert(1)</script> <b>negrito</b>');
    check('Nenhum script executado e nenhum negrito aplicado', !dialog && (await page.$$eval('.sss-log b, pre b', (b) => b.length)) === 0);
    await login('admin');
    await go(`/tickets/detail/${state.tickets.erro_hml}`);
    await expectText('Ticket com erro: o que aconteceu, o que fazer e o detalhe técnico', 'Deu erro', 'O que aconteceu', 'O que fazer agora', 'EXIT_ERROR');
    await sleep(4000);
    await expectText('Ticket encerrado: o log termina com "Log completo." (CR-018b)', 'Log completo.');
    await snap('Detalhe de ticket que deu erro', { full: true });
    // Fase 4: logs 100% em disco compartilhado (zero CLOB)
    const errId = state.tickets.erro_hml;
    const logBase = path.join(APP, 'var', 'logs');
    const errLogFile = findFileByPrefix(path.join(logBase, 'gfpreprod', 'contar_linhas_arquivo'), `ticket_${errId}_`);
    const errLogMode = errLogFile ? (dfs.statSync(errLogFile).mode & 0o777) : 0;
    check('Fase 4: arquivo de log gravado em disco compartilhado (var/logs/) com permissão 0600',
        !!errLogFile && errLogMode === 0o600,
        errLogFile ? `${errLogFile.replace(APP, '')} (modo ${errLogMode.toString(8)})` : 'ausente');
    const chunkRes = await fetchJson(`/logs/chunk?ticket_id=${errId}&offset=0`);
    check('Fase 4: /logs/chunk lê direto do disco com next_offset e terminal=true',
        chunkRes.status === 200 && chunkRes.data && chunkRes.data.terminal === true &&
        chunkRes.data.unavailable === false && chunkRes.data.next_offset > 0 &&
        String(chunkRes.data.text || '').includes('Arquivo nao encontrado'),
        chunkRes.data ? `status=${chunkRes.status} next_offset=${chunkRes.data.next_offset}` : `status=${chunkRes.status}`);
    const dlRes = await fetchInfo(`/logs/download?ticket_id=${errId}`);
    check('Fase 4: /logs/download faz streaming direto do disco (text/plain, nosniff)',
        dlRes.status === 200 && /text\/plain/i.test(dlRes.ct || '') &&
        dlRes.nosniff === 'nosniff' && (dlRes.cd || '').includes(`ticket_${errId}.log`) && dlRes.len > 0,
        `${dlRes.status} ${dlRes.len} bytes`);
    const agAppLog = findFileByPrefix(path.join(logBase, 'internal', 'app', AGENT_ID), 'sss_');
    const webAppLog = findFileByPrefix(path.join(logBase, 'internal', 'app', 'web0001'), 'sss_');
    check(`Fase 4: logs internos isolados por instância (internal/app/${AGENT_ID} e web0001)`,
        !!agAppLog && !!webAppLog,
        `agente=${agAppLog ? path.basename(agAppLog) : 'ausente'}, web=${webAppLog ? path.basename(webAppLog) : 'ausente'}`);
    note('Fase 4: logs de execução (0600) e de aplicação operam 100% em disco ([storage] log_base_dir = var/logs, retenção 730 dias), sem coluna CLOB em tbsss_tickets e com mascaramento em tempo real (ticket_masker) na leitura e download Web.');
};

CTS['CT-08'] = async () => {
    begin('CT-08', 'Cancelamento de ticket');
    const longo = await startLongTicket('longo2');
    await login('admin');
    await go(`/tickets/detail/${longo}`);
    const page2 = await browser.newPage();
    const cookies = await page.cookies();
    await page2.setCookie(...cookies);
    await page2.goto(`${BASE_URL}/tickets/detail/${longo}`, { waitUntil: 'networkidle0' });
    await page.bringToFront();
    await clickText('button', 'Cancelar este pedido');
    await expectText('A janela explica o efeito do cancelamento de um ticket rodando', `Cancelar o pedido #${longo}`);
    await snap('Confirmação de cancelamento');
    await confirmModal();
    await expectText('Rodando: "Cancelamento solicitado ao agente; ele vai encerrar a execução."',
        'Cancelamento solicitado ao agente; ele vai encerrar a execução.');
    // segunda aba, aberta antes do pedido
    await page2.bringToFront();
    const btns = await page2.$$('button');
    for (const b of btns) {
        if ((await b.evaluate((e) => e.innerText)).includes('Cancelar este pedido')) { await b.click(); break; }
    }
    await sleep(600);
    const sub = await page2.$$('.modal button[type="submit"]');
    for (const s of sub) {
        if (await s.evaluate((e) => e.getBoundingClientRect().width > 0)) {
            await Promise.all([page2.waitForNavigation({ waitUntil: 'networkidle0' }), s.click()]);
            break;
        }
    }
    const t2 = await page2.evaluate(() => document.body.innerText);
    check('Segunda aba (aberta antes do pedido): "O cancelamento já havia sido solicitado." ou "O ticket já estava encerrado."',
        t2.includes('O cancelamento já havia sido solicitado.') || t2.includes('O ticket já estava encerrado.'));
    await page.bringToFront();
    const fim = await waitStatus(longo, ['Cancelado'], 90);
    check(`Ticket #${longo} cancelado pelo agente real (processo encerrado)`, fim.includes('Cancelado'));
    await sleep(3000);
    await snap('Ticket após o pedido de cancelamento', { full: true });
    await expectNoText('O botão Cancelar este pedido some do ticket terminado', 'Cancelar este pedido');
    await page2.close();
    // ticket esperando (agendado para daqui a 2 horas) do op.prod: vai direto para a listagem geral
    await login('op.prod');
    let agendadoModalOk = false;
    const esp = await createTicket('gerar_hash_arquivo', 'CLONE2', { arq_origem: FILE_EXTRATO }, {
        scheduledAt: localIso(120),
        beforeConfirm: async () => {
            const detailHidden = await page.$eval('[data-ref="submitDetail"]', (e) => e.hidden);
            const listDanger = await page.$('.modal .btn-danger[type="submit"][value="list"]') !== null;
            const noteVisible = await page.$eval('[data-ref="scheduledNote"]', (e) => !e.hidden);
            agendadoModalOk = detailHidden && listDanger && noteVisible;
        },
    });
    state.tickets.esperando = esp;
    saveState();
    check('Modal de disparo agendado oculta "Criar e ver detalhe", avisa e destaca "Criar e ir para a lista" em vermelho (produção)',
        agendadoModalOk);
    check('Ticket agendado redireciona automaticamente para a listagem geral (/tickets/index)',
        !!esp && page.url().includes('/tickets/index'), page.url().replace(BASE_URL, ''));
    await expectText('Flash de criação do ticket agendado na listagem geral', `Ticket #${esp} criado com sucesso.`);
    await expectText('Ticket agendado futuro aparece na lista com "Agendado p/" abaixo de Esperando', 'Agendado p/');
    await go(`/tickets/detail/${esp}`);
    await expectText('Ticket agendado fica Esperando', 'Esperando');
    await clickText('button', 'Cancelar este pedido');
    await confirmModal();
    await expectText('Esperando: o ticket fica Cancelado imediatamente', 'Cancelado');
    note('Cada pedido de cancelamento gera TICKET_CANCEL na auditoria (conferido no CT-19).');
};

CTS['CT-09'] = async () => {
    begin('CT-09', 'Reexecução de ticket');
    await login('op.prod');
    const orig = state.tickets.ok_prod;
    await go(`/tickets/detail/${orig}`);
    await clickText('button', 'Rodar de novo');
    await expectText('A janela explica que um novo pedido será criado com as mesmas respostas', 'Um novo pedido será criado com as mesmas respostas');
    await snap('Confirmação de reexecução');
    await confirmModal();
    const novo = ticketFromUrl();
    state.tickets.rerun = novo;
    saveState();
    await expectText('"Ticket #N criado como reexecução do ticket #orig."', `Ticket #${novo} criado como reexecução do ticket #${orig}.`);
    await snap('Ticket criado por reexecução', { full: true });
    await waitStatus(novo, ['Deu certo', 'Deu erro'], 120);
    await go(`/tickets/detail/${orig}`);
    await expectText('O ticket original lista a reexecução', `#${novo}`);
    note('Fase 5: a reexecução lê os parâmetros diretamente de submitted_params (VARCHAR2(4000 CHAR)) em tbsss_tickets, sem tabela filha tbsss_ticket_answer.');
    // cadastro mudou: parametro obrigatorio novo no gerar_hash_arquivo
    await login('admin');
    await go(`/admin_scripts/parameters/${state.scripts.gerar_hash_arquivo}`);
    const linksAntes = await page.$eval('[data-links]', (e) => e.getAttribute('data-links'));
    state.linksGerarHash = linksAntes;
    saveState();
    const avail = JSON.parse(await page.$eval('[data-available]', (e) => e.getAttribute('data-available')));
    const extra = avail.find((p) => p.code === 'termo_busca');
    const atuais = JSON.parse(linksAntes).map((l) => ({ parameter_id: l.id, required: l.required, default_value_override: l.default_value_override || '',
        keep_secret: l.sensitive && l.has_override && !l.default_value_override }));
    atuais.push({ parameter_id: extra.id, required: true, default_value_override: '', keep_secret: false });
    await page.$eval('input[name="links_json"]', (e, v) => { e.value = v; }, JSON.stringify(atuais));
    await page.$eval('form[action*="save_parameters"]', (f) => f.submit());
    await page.waitForNavigation({ waitUntil: 'networkidle0' });
    await expectText('Vínculo obrigatório novo (termo_busca) salvo no gerar_hash_arquivo', 'Parâmetros salvos:', 'termo_busca');
    await login('op.prod');
    await go(`/tickets/detail/${orig}`);
    await clickText('button', 'Rodar de novo');
    await confirmModal();
    await expectText('Cadastro mudou: volta ao formulário com o aviso', 'Não foi possível reexecutar automaticamente');
    check('Nenhum ticket criado (continua no disparo)', page.url().includes('/tickets/new'), page.url().replace(BASE_URL, ''));
    await login('admin');
    await go(`/admin_scripts/parameters/${state.scripts.gerar_hash_arquivo}`);
    const restaura = JSON.parse(linksAntes).map((l) => ({ parameter_id: l.id, required: l.required, default_value_override: l.default_value_override || '',
        keep_secret: l.sensitive && l.has_override && !l.default_value_override }));
    await page.$eval('input[name="links_json"]', (e, v) => { e.value = v; }, JSON.stringify(restaura));
    await page.$eval('form[action*="save_parameters"]', (f) => f.submit());
    await page.waitForNavigation({ waitUntil: 'networkidle0' });
    const depois = await page.$eval('[data-links]', (e) => JSON.parse(e.getAttribute('data-links')).map((l) => l.code).join(','));
    check('Vínculo desfeito ao final (cadastro restaurado)', !depois.includes('termo_busca'), depois);
    await login('op.prod');
    await go(`/tickets/detail/${state.tickets.ok_admin}`);
    await expectNoText('Ticket de outro usuário: sem o botão Rodar de novo', 'Rodar de novo');
};

CTS['CT-10'] = async () => {
    begin('CT-10', 'Perfil somente leitura (consulta)');
    await login('consulta');
    await go('/tickets/index');
    await expectText('A lista mostra tickets dos ambientes do perfil', 'GFPREPROD', 'CLONE2');
    await snap('Lista de tickets do consulta', { full: true });
    await go(`/tickets/detail/${state.tickets.ok_hml}`);
    await expectNoText('Detalhe sem Cancelar e sem Rodar de novo', 'Cancelar este pedido', 'Rodar de novo');
    await expectText('O log é visível', 'Log');
    await snap('Detalhe sem ações para o consulta', { full: true });
    const st = await go('/tickets/new');
    await expectText('Disparo direto pela URL: acesso negado', 'Você não tem permissão para abrir esta página.');
    check('Status HTTP 403', st === 403, 'status ' + st);
    await snap('Página de acesso negado (403) no disparo');
};

// Fecha o modal aberto sem confirmar (Esc, como o usuario).
async function closeModal() {
    await page.keyboard.press('Escape');
    await sleep(400);
}

// Id do registro a partir da lista (link de edicao na linha que contem `name`).
async function idFromList(listPath, name, linkPart) {
    await go(listPath);
    return page.$$eval('table tbody tr', (trs, args) => {
        for (const tr of trs) {
            const cells = Array.from(tr.querySelectorAll('td')).map((td) => td.innerText.trim());
            if (cells.includes(args.name) || tr.innerText.split(/\s+/).includes(args.name)) {
                const a = Array.from(tr.querySelectorAll('a')).find((x) => x.getAttribute('href').includes(args.linkPart));
                const m = a && a.getAttribute('href').match(/\/(\d+)(?:$|\?)/);
                if (m) return parseInt(m[1], 10);
            }
        }
        return null;
    }, { name, linkPart });
}

async function registroTexto() {
    return page.evaluate(() => {
        const sec = document.querySelector('section[aria-labelledby="title-record"]');
        return sec ? sec.innerText.replace(/\s+/g, ' ').trim() : '';
    });
}

async function errorOf(field) {
    // components/form_field.html usa o sufixo -erro; os formularios proprios (disparo, regra) usam -error.
    return page.$eval(`#field-${field}-erro, #field-${field}-error`, (e) => e.innerText.trim()).catch(() => '');
}

const RUN = (() => { const d = new Date(); return String(d.getHours()).padStart(2, '0') + String(d.getMinutes()).padStart(2, '0'); })();
const ENV_NOVO = `${STAMP}_${RUN}`;  // ambiente criado no CT-11 (fica inativo no fim); um por rodada
const PRF_NOVO = `${STAMP}_P${RUN}`;  // perfil criado no CT-12 (fica inativo no fim); um por rodada
const PRM_SIGILOSO = 'documento_cliente_hml';

CTS['CT-11'] = async () => {
    begin('CT-11', 'Gestão de Ambientes');
    await login('admin');
    await go('/admin_environments/index');
    await expectTextCI('Lista com os ambientes do DEV e a coluna Produção', 'CLONE1', 'CLONE2', 'CLONE6', 'CLONE7', 'GFPREPROD', 'Produção');
    await snap('Lista de ambientes');
    await go('/admin_environments/form');
    await fill('#field-name', '  QA_01  ');
    await fill('#field-description', 'Ambiente de teste');
    await submit('/admin_environments/save');
    await expectText('Nome com espaços em volta recusado e aviso no topo',
        'Não use espaços no início nem no fim.', 'Alguns campos precisam de correção.');
    await snap('Identificador com espaços recusado');
    await go('/admin_environments/form');
    await fill('#field-name', ENV_NOVO);
    await fill('#field-description', `Ambiente criado na homologação de ${RUN_DATE_BR}`);
    await submit('/admin_environments/save');
    await expectText('Inclusão válida: mensagem de sucesso', 'Ambiente salvo com sucesso.');
    const envId = await idFromList(`/admin_environments/index?name=${ENV_NOVO}`, ENV_NOVO, '/admin_environments/form/');
    state.envNovo = envId;
    saveState();
    check(`Ambiente ${ENV_NOVO} gravado`, !!envId, '#' + envId);
    // Batimento A1 (30/10/2026): o duplicado vem da UK com o prefixo do banco (uk_s3dev_env_name etc.); a tela
    // precisa da mensagem do campo, nao da generica, com qualquer prefixo.
    await go('/admin_environments/form');
    await fill('#field-name', ENV_NOVO);
    await fill('#field-description', 'Mesmo nome de novo');
    await submit('/admin_environments/save');
    await expectText('Nome repetido: mensagem do campo, com o prefixo do banco', 'Já existe um ambiente com este nome.');
    await snap('Nome de ambiente repetido recusado');
    await go(`/admin_environments/form/${envId}`);
    check('Ambiente novo nasce fora de produção (caixa desmarcada, CR-017a)',
        await page.$eval('#field-is_production', (e) => !e.checked));
    await go(`/admin_environments/form/${envId}`);
    await fill('#field-description', `Ambiente criado na homologação de ${RUN_DATE_BR} (descrição alterada)`);
    await submit('/admin_environments/save');
    await expectText('Alteração: mensagem de sucesso', 'Ambiente salvo com sucesso.');
    await go(`/admin_environments/form/${envId}`);
    const registroAntes = await registroTexto();
    await sleep(1100);
    await submit('/admin_environments/save');
    await go(`/admin_environments/form/${envId}`);
    const registroDepois = await registroTexto();
    check('Salvar sem mudança não grava nada (o quadro Registro não muda)', registroAntes && registroAntes === registroDepois, registroDepois);
    const gfId = await idFromList('/admin_environments/index', 'GFPREPROD', '/admin_environments/form/');
    await go(`/admin_environments/form/${gfId}`);
    check('GFPREPROD marcado como ambiente de produção no cadastro (seed do CR-017a)',
        await page.$eval('#field-is_production', (e) => e.checked));
    await snap('Ambiente com a caixa Ambiente de produção', { full: true });
    // CR-018g: o DSN do seed, sem porta (host/serviço), é aceito, e o ambiente do seed pode ser editado
    const dsn = await page.$eval('#field-connection', (e) => e.value).catch(() => '');
    check('DSN do seed sem porta (host/serviço)', /^[^:/]+\/\S+$/.test(dsn), dsn ? 'formato host/serviço' : 'campo não encontrado');
    for (const marcar of [false, true]) {
        await go(`/admin_environments/form/${gfId}`);
        await page.$eval('#field-is_production', (e, v) => { e.checked = v; }, marcar);
        await submit('/admin_environments/save');
        await expectText(`GFPREPROD salvo com produção ${marcar ? 'remarcada' : 'desmarcada'} (DSN sem porta aceito, CR-018g)`,
            'Ambiente salvo com sucesso.');
    }
    await go(`/admin_environments/form/${gfId}`);
    check('GFPREPROD volta a ser produção', await page.$eval('#field-is_production', (e) => e.checked));
    await clickText('button', 'Desativar');
    await expectText('A desativação mostra o impacto antes de confirmar', 'Desativar ambiente');
    await snap('Confirmação de desativação de ambiente');
    await closeModal();
    await go(`/admin_environments/form/${envId}`);
    await clickText('button', 'Desativar');
    await confirmModal();
    await expectText(`Ambiente ${ENV_NOVO} desativado ao final (não recebe execuções)`, 'Inativo');
    note(`O ambiente ${ENV_NOVO} fica cadastrado e inativo como evidência (inclusão, alteração e desativação na auditoria).`);
};

CTS['CT-12'] = async () => {
    begin('CT-12', 'Gestão de Perfis e matriz de permissões');
    await login('admin');
    await go('/admin_profiles/index');
    await expectText(`Lista com os 3 perfis do seed e o ${PRF_RESTRITO} do PREPARO`, 'ADMINISTRADOR', 'OPERADOR', 'CONSULTA',
        PRF_RESTRITO);
    await snap('Lista de perfis');
    const ro = await idFromList('/admin_profiles/index?name=CONSULTA', 'CONSULTA', '/admin_profiles/form/');
    await go(`/admin_profiles/form/${ro}`);
    await clickText('button', 'Desativar');
    await expectText('A confirmação diz o efeito e quem é afetado',
        'Os usuários deste perfil perdem o acesso e têm a sessão encerrada no próximo clique.', 'consulta');
    await snap('Desativação de perfil com usuários afetados');
    await closeModal();
    const hml = await restritoProfileId();
    state.profiles = Object.assign(state.profiles || {}, { CONSULTA: ro, RESTRITO: hml });
    await go(`/admin_profiles/matrix/${hml}`);
    await clickText('button[data-tab]', 'Ambientes');
    const marcou = await page.evaluate(() => {
        const toggle = (name, txt) => {
            const box = Array.from(document.querySelectorAll(`input[name="${name}"]`))
                .find((i) => (i.closest('label, li, tr, div') || i.parentElement).innerText.includes(txt));
            if (box) box.click();
            return !!box;
        };
        return toggle('ambs', 'CLONE7') && toggle('funcs', 'VIEW_AUDIT');
    });
    check('Marcações feitas na matriz (−CLONE7, +VIEW_AUDIT)', marcou);
    await sleep(400);
    await expectText('Contador de alterações pendentes', '2 alterações pendentes.');
    await snap('Matriz de permissões (aba Ambientes)');
    await clickText('button', 'Revisar e salvar');
    await expectText('Resumo da revisão no formato +código / -amb:nome', '+VIEW_AUDIT', '-amb:CLONE7');
    await snap('Revisão das alterações da matriz');
    await closeModal();
    note(`A revisão foi cancelada: a matriz do ${PRF_RESTRITO} não foi alterada neste CT.`);
    const adm = await idFromList('/admin_profiles/index?name=ADMINISTRADOR', 'ADMINISTRADOR', '/admin_profiles/form/');
    state.profiles.ADMINISTRADOR = adm;
    saveState();
    await go(`/admin_profiles/form/${adm}`);
    const temDesativar = await clickText('button', 'Desativar');
    if (temDesativar) {
        await confirmModal();
        await expectText('Desativar o próprio perfil é negado', 'Você não pode desativar o seu próprio perfil.');
    } else {
        check('O próprio perfil não oferece Desativar', true);
    }
    await go(`/admin_profiles/form/${adm}`);
    await page.$eval('[name="is_admin"]', (e) => { if (e.type === 'checkbox') e.checked = false; else e.value = 'N'; });
    await submit('/admin_profiles/save');
    await expectText('Remover o acesso administrativo do próprio perfil é negado',
        'Você não pode remover o acesso administrativo do seu próprio perfil.');
    // CR-018b: perfil novo segue direto para a matriz (sem permissões ele não faz nada)
    await go('/admin_profiles/form');
    await fill('#field-name', PRF_NOVO);
    await fill('#field-description', `Perfil criado na homologação de ${RUN_DATE_BR}`);
    await submit('/admin_profiles/save');
    check('Incluir perfil abre a matriz de permissões (CR-018b)', page.url().includes('/admin_profiles/matrix/'),
        page.url().replace(BASE_URL, ''));
    await expectText('Mensagem do perfil novo', 'Perfil incluído. Agora marque o que ele pode fazer.');
    await snap('Perfil incluído: matriz aberta na hora', { full: true });
    const novo = await idFromList(`/admin_profiles/index?name=${PRF_NOVO}`, PRF_NOVO, '/admin_profiles/form/');
    state.profiles.novo = novo;
    saveState();
    await go(`/admin_profiles/form/${novo}`);
    await clickText('button', 'Desativar');
    await confirmModal();
    await expectText(`Perfil ${PRF_NOVO} desativado ao final`, `Perfil ${PRF_NOVO} desativado.`);
};

CTS['CT-13'] = async () => {
    begin('CT-13', 'Quem pode o quê');
    await login('admin');
    await go(`/admin_profiles/who_can?script=${state.scripts.contar_linhas_arquivo}`);
    await expectText('Por script: perfis ativos, por quê, onde e usuários ativos', 'ADMINISTRADOR', 'OPERADOR',
        PRF_RESTRITO);
    await expectText('Motivo com o nome do cadastro: "tem Rodar Scripts…" (CR-018b)', 'tem Rodar Scripts');
    await expectNoText('Sem o nome antigo Disparar Scripts', 'Disparar Scripts');
    await snap('Quem pode o quê: perfis que podem rodar o contar_linhas_arquivo', { full: true });
    const gf = await page.$$eval('#field-environment option', (os) => (os.find((o) => o.innerText.trim() === 'GFPREPROD') || {}).value);
    await go(`/admin_profiles/who_can?environment=${gf}`);
    await expectText('Por ambiente: quem roda o quê no GFPREPROD', 'GFPREPROD', PRF_RESTRITO);
    const ok = await clickText('table a', PRF_RESTRITO, { navigate: true });
    check('O nome do perfil leva à matriz de permissões', ok && page.url().includes('/admin_profiles/matrix/'), page.url().replace(BASE_URL, ''));
    await login('op.prod');
    const st = await go('/admin_profiles/who_can');
    check('op.prod: acesso negado (403)', st === 403 && (await has('Você não tem permissão para abrir esta página.')), 'status ' + st);
};

CTS['CT-14'] = async () => {
    begin('CT-14', 'Gestão de Usuários');
    // bloqueio real do consulta: 5 tentativas erradas pelo login
    for (let i = 0; i < 5; i++) await login('consulta', 'senha-errada-ct14');
    await expectText('Depois de 5 falhas a conta fica bloqueada', 'Houve muitas tentativas com a senha errada.');
    await login('admin');
    await go('/admin_users/index');
    await expectText(`Lista com os 3 usuários do seed e o ${USR_RESTRITO} do PREPARO`, 'admin', 'op.prod', 'consulta', USR_RESTRITO);
    await snap('Lista de usuários');
    await go('/admin_users/index?state=B');
    await expectText('Filtro Bloqueados mostra o consulta', 'consulta');
    const prod = await idFromList('/admin_users/index', 'op.prod', '/admin_users/form/');
    const cons = await idFromList('/admin_users/index', 'consulta', '/admin_users/form/');
    const admId = await idFromList('/admin_users/index', 'admin', '/admin_users/form/');
    state.users = { op_prod: prod, consulta: cons, admin: admId };
    saveState();
    await go(`/admin_users/form/${prod}`);
    await clickText('button', 'Desativar');
    await expectText('Desativar mostra a confirmação', 'Desativar usuário op.prod');
    await closeModal();
    await fill('#field-password', 'curta');
    await fill('#field-confirmation', 'curta');
    await clickText('button', 'Redefinir senha');
    await confirmModal();
    await expectText('Senha fora da política é recusada com a explicação', 'Mínimo de 12 caracteres');
    await go(`/admin_users/form/${prod}`);
    await fill('#field-password', SEED_PASS);
    await fill('#field-confirmation', SEED_PASS);
    await clickText('button', 'Redefinir senha');
    await confirmModal();
    await expectNoText('Senha válida aceita (a senha nunca aparece na tela)', SEED_PASS);
    note('A redefinição do op.prod usou a própria senha inicial, para o usuário continuar com a senha documentada.');
    await go(`/admin_users/form/${prod}`);
    await snap('Edição de usuário', { full: true });
    await fill('#field-name', 'Operador\tProducao');
    await submit('/admin_users/save');
    await expectText('Texto livre com caractere de controle é recusado com explicação', 'caracteres de controle');
    await go(`/admin_users/form/${cons}`);
    await clickText('button', 'Desbloquear');
    await confirmModal();
    await expectText('Desbloquear: mensagem de sucesso', 'Usuário consulta desbloqueado.');
    const okCons = await login('consulta');
    check('consulta volta a entrar depois do desbloqueio', okCons);
    await login('admin');
    await go(`/admin_users/form/${admId}`);
    const temDes = await clickText('button', 'Desativar');
    if (temDes) {
        await confirmModal();
        await expectText('Desativar o próprio usuário é negado', 'não pode');
    } else {
        check('O próprio usuário não oferece Desativar', true);
    }
};

CTS['CT-15'] = async () => {
    begin('CT-15', 'Dicionário de Parâmetros');
    await login('admin');
    await go('/admin_parameters/index?size=50');
    await expectText('Lista com os parâmetros do seed', 'arq_origem', 'caminho_arquivo', 'tipo_hash');
    await snap('Lista de parâmetros', { full: true });
    await go('/admin_parameters/form');
    const codeMax = await page.$eval('#field-code', (e) => e.getAttribute('maxlength'));
    const flagMax = await page.$eval('#field-param_flag', (e) => e.getAttribute('maxlength'));
    check('Dicionário de Parâmetros aceita código e flag até 100 caracteres',
        codeMax === '100' && flagMax === '100', `code=${codeMax} flag=${flagMax}`);
    let pid = await idFromList(`/admin_parameters/index?code=${PRM_SIGILOSO}`, PRM_SIGILOSO, '/admin_parameters/form/');
    if (!pid) {
        await go('/admin_parameters/form');
        await fill('#field-code', PRM_SIGILOSO);
        await fill('#field-label', 'Documento do cliente (CPF)');
        await fill('#field-description', 'Somente os 11 números do CPF.');
        await fill('#field-component_type', 'TEXT');
        await fill('#field-param_flag', '--documento');
        await fill('#field-validation_regex', '^[0-9]{11}$');
        await page.$eval('[name="sensitive"]', (e) => { if (e.type === 'checkbox') e.checked = true; else e.value = 'Y'; });
        await submit('/admin_parameters/save');
        await expectText('Parâmetro sigiloso incluído', 'Parâmetro salvo com sucesso.');
        pid = await idFromList(`/admin_parameters/index?code=${PRM_SIGILOSO}`, PRM_SIGILOSO, '/admin_parameters/form/');
    }
    state.prmSigiloso = pid;
    saveState();
    await go(`/admin_parameters/form/${pid}`);
    await expectText('Parâmetro sigiloso com o aviso de credenciais',
        'Parâmetros sigilosos são entregues no ambiente em memória (SSS_PARAM_<CÓDIGO>), nunca em argumentos');
    await fill('#field-test_value', '12345678901');
    await clickText('button', 'Testar', { wait: 1500 });
    const okValido = await text();
    await fill('#field-test_value', 'abc');
    await clickText('button', 'Testar', { wait: 1500 });
    const okInvalido = await text();
    check('Testar: valor válido aceito e inválido recusado com mensagem', okValido !== okInvalido);
    await snap('Parâmetro sigiloso', { full: true });
    note(`O parâmetro ${PRM_SIGILOSO} fica cadastrado (sem vínculo com scripts) como evidência.`);
    // CR-018b: parâmetro usado por script ativo não oferece Desativar (seria negado); diz o que fazer antes
    const cam = await idFromList('/admin_parameters/index?code=caminho_arquivo', 'caminho_arquivo', '/admin_parameters/form/');
    state.prmCaminho = cam;
    saveState();
    await go(`/admin_parameters/form/${cam}`);
    await expectText('caminho_arquivo (usado por script ativo): aviso do que fazer antes de desativar',
        'Para desativar este parâmetro, tire-o antes dos scripts ativos que o usam:', 'contar_linhas_arquivo');
    check('caminho_arquivo: sem o botão Desativar', !(await page.$$eval('button', (bs) => bs.some((b) =>
        b.innerText.trim() === 'Desativar' && b.getBoundingClientRect().width > 0))));
    await snap('Parâmetro usado por script ativo: sem Desativar, com o aviso', { full: true });
};

CTS['CT-16'] = async () => {
    begin('CT-16', 'Gestão de Scripts, homologação e vínculo de parâmetros');
    await login('admin');
    await go('/admin_scripts/index');
    await expectText('Lista com o caminho de cada script (relativo à pasta base, CR-023)', 'utilitarios/');
    await snap('Lista de scripts');
    const sid = state.scripts.contar_linhas_arquivo;
    const original = 'utilitarios/contar_linhas_arquivo.sh';
    await go(`/admin_scripts/form/${sid}`);
    const campo = await page.$eval('#field-path_file', (e) => e.value);
    check('Arquivo do script com o caminho relativo à pasta base (CR-023)', campo === original, campo);
    await expectText('Formulário exibe código (#id), pasta exclusiva script_<id> e atalho Entradas do script',
        `#${sid}`, `script_${sid}`, 'Entradas do script');
    await expectText('Ajuda do campo com os dois exemplos de caminho', '/opt/automacoes/scripts/', 'relativo à', 'pasta base');
    await expectText('Formulário explica ajuda de Nome e exemplos de montagem', 'Nome único do script, até 60 caracteres', 'NOMEADO passa --flag valor');
    await snap('Edição de script com o caminho completo', { full: true });
    const casos = [
        ['./contar_linhas_arquivo.sh', 'Escreva o caminho sem // repetida, sem ./ e sem / no fim.'],
        ['/opt/automacoes/../scripts/contar.sh', "O caminho não pode conter '..'."],
        ['utilitarios/../contar.sh', "O caminho não pode conter '..'."],
        ['/etc/passwd', 'Scripts não podem ficar em pastas do sistema'],
        ['/opt/automacoes/scripts/', 'Escreva o caminho sem // repetida, sem ./ e sem / no fim.'],
        [path.join(APP, 'src', 'sss', 'x.py'), 'Scripts não podem ficar na pasta da aplicação'],
    ];
    for (const [valor, msg] of casos) {
        await go(`/admin_scripts/form/${sid}`);
        await fill('#field-path_file', valor);
        await submit('/admin_scripts/save');
        check(`Caminho "${valor}" recusado`, (await errorOf('path_file')).includes(msg), await errorOf('path_file'));
    }
    await go(`/admin_scripts/form/${sid}`);
    await fill('#field-name', 'App');
    await submit('/admin_scripts/save');
    check('Nome "App" recusado como reservado', (await errorOf('name')).includes('Este nome é reservado pelo sistema.'), await errorOf('name'));
    await go(`/admin_scripts/form/${sid}`);
    await fill('#field-path_file', 'utilitarios/contar_linhas_arquivo_nova.sh');
    await submit('/admin_scripts/save');
    await expectText('Arquivo que não existe neste servidor: salvo, com a nota de que o agente confere na execução',
        'Script salvo com sucesso.', 'agente');
    await snap('Script salvo com a nota de conferência pelo agente');
    await go(`/admin_scripts/form/${sid}`);
    await fill('#field-path_file', original);
    await submit('/admin_scripts/save');
    await go(`/admin_scripts/form/${sid}`);
    const atual = await page.$eval('#field-path_file', (e) => e.value);
    check('Caminho original restaurado', atual === original, atual);
    const inputDir = path.join(INPUT_BASE, `script_${sid}`);
    check(`Pasta exclusiva script_${sid} criada idempotentemente em disco (0750)`,
        dfs.existsSync(inputDir) && (dfs.statSync(inputDir).mode & 0o777) === 0o750, inputDir.replace(APP, ''));
    await go('/admin_upload_dirs/index?code=SSS_ENTRADA_CONTAR_LINHAS_ARQUIVO');
    await expectNoText('Salvar script não cria diretório automático SSS_ENTRADA_* em tbsss_upload_dirs',
        'SSS_ENTRADA_CONTAR_LINHAS_ARQUIVO');
    await go(`/admin_scripts/homologation/${sid}`);
    await expectText('Homologação por ambiente com os 5 ambientes ativos', 'CLONE1', 'CLONE2', 'CLONE6', 'CLONE7', 'GFPREPROD');
    await snap('Homologação por ambiente');
    await go(`/admin_scripts/parameters/${sid}`);
    await clickText('button', 'Pré-visualizar', { wait: 1500 });
    await expectText('Vínculo de parâmetros com a prévia do comando', 'caminho_arquivo');
    await snap('Vínculo de parâmetros', { full: true });
    await checkScriptSortOrder();
};

// CR-041: ordem de exibicao dos scripts (sort_order, padrao 100, 0 a 99999). A lista do cadastro segue por nome,
// com a coluna Ordem (D-S3); o campo do formulario muda a posicao em Rodar um script (o script que aparece por
// ultimo passa a vir primeiro com 10); a auditoria registra sort_order: 100 -> 10; o finally devolve o 100.
async function cardsInOrder() {
    await go('/tickets/catalog');
    return page.$$eval('li.sss-card-routine', (cards) => cards.map((c) => {
        const a = c.querySelector('a[href*="/tickets/history/"]');
        return { name: ((c.querySelector('h3') || {}).innerText || '').trim(),
            id: a ? (a.getAttribute('href').match(/history\/(\d+)/) || [])[1] : null };
    }));
}

async function sortOrderSave(sid, value) {
    await go(`/admin_scripts/form/${sid}`);
    await fill('#field-sort_order', value);
    await submit('/admin_scripts/save');
}

async function checkScriptSortOrder() {
    await go('/admin_scripts/index?size=100');
    const heads = await page.$$eval('table.sss-table thead th', (ths) => ths.map((t) => t.textContent.trim()));
    const nameCol = heads.indexOf('Nome') + 1;
    const names = await page.$$eval(`table.sss-table tbody tr td:nth-child(${nameCol > 0 ? nameCol : 2})`,
        (tds) => tds.map((t) => t.innerText.trim()));
    check('Lista do cadastro com a coluna Código (id) antes de Nome',
        heads[0] === 'Código' && heads[1] === 'Nome', heads.join(' | '));
    check('Lista do cadastro com a coluna Ordem (CR-041)', heads.includes('Ordem'), heads.join(' | '));
    check('Lista do cadastro continua por nome (D-S3)',
        names.length > 1 && names.join('\n') === names.slice().sort().join('\n'), names.slice(0, 5).join(', ') + '…');
    const before = await cardsInOrder();
    const alvo = before[before.length - 1];
    if (!alvo || !alvo.id || before.length < 2) {
        check('Rodar um script com dois ou mais cartões para conferir a ordem', false, before.length + ' cartão(ões)');
        return;
    }
    await go(`/admin_scripts/form/${alvo.id}`);
    const inicial = await page.$eval('#field-sort_order', (e) => e.value).catch(() => '');
    check(`Ordem de exibição de ${alvo.name} sem cadastro: 100`, inicial === '100', inicial);
    await expectText('Formulário explica a Ordem de exibição', 'Ordem de exibição', 'o menor aparece primeiro',
        'em branco vale 100', 'passos de 10');
    await sortOrderSave(alvo.id, '100000');
    check('Ordem fora da faixa (100000) recusada no campo',
        (await errorOf('sort_order')).includes('Informe um número de 0 a 99999'), await errorOf('sort_order'));
    const audFilter = { entity: 'tbsss_scripts', entity_id: String(alvo.id), action: 'UPDATE' };
    const audBefore = await auditRows(audFilter);
    try {
        await sortOrderSave(alvo.id, '10');
        await expectText(`Ordem 10 salva em ${alvo.name}`, 'Script salvo com sucesso.');
        const valor = await page.$eval('#field-sort_order', (e) => e.value).catch(() => '');
        check('Formulário mostra a ordem salva (10)', valor === '10', valor);
        await snap(`Gestão de Scripts: ${alvo.name} com a ordem de exibição 10`, { full: true });
        const after = await cardsInOrder();
        check(`${alvo.name}, antes o último cartão, passa a ser o primeiro em Rodar um script`,
            after.length === before.length && after[0].id === alvo.id,
            `antes: ${before[0].name} … ${alvo.name}; depois: ${after[0].name}`);
        await clickText('button[data-action="expandAll"]', 'Expandir tudo');
        await snap(`Rodar um script: ${alvo.name} primeiro pela ordem de exibição`, { full: true });
        const rows = newRows(await auditRows(audFilter), audBefore);
        check('Auditoria UPDATE do script com sort_order: 100 -> 10',
            rows.length === 1 && rows[0].detail.includes('sort_order: 100 -> 10'), rows.map((r) => r.detail).join(' || '));
    } finally {
        await sortOrderSave(alvo.id, '100');
    }
    await go(`/admin_scripts/form/${alvo.id}`);
    const final = await page.$eval('#field-sort_order', (e) => e.value).catch(() => '');
    check(`Ordem de ${alvo.name} devolvida ao padrão (100) no fim`, final === '100', final);
    const restored = await cardsInOrder();
    check('Rodar um script volta à ordem de antes', restored.map((c) => c.id).join(',') === before.map((c) => c.id).join(','));
}

function hhmm(offsetMin) {
    const d = new Date(Date.now() + offsetMin * 60000);
    return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
}

async function scheduleRow(name) {
    return page.$$eval('table tbody tr', (trs, n) => {
        const tr = trs.find((t) => t.innerText.includes(n));
        return tr ? tr.innerText : '';
    }, name);
}

// Formulario de modal de estado (pausar/retomar) da linha da regra, pelo id oculto.
async function ruleAction(p, action, ruleId) {
    const forms = await p.$$(`form[action*="/schedules/${action}"]`);
    for (const f of forms) {
        const id = await f.$eval('input[name="id"]', (e) => e.value).catch(() => '');
        if (id === String(ruleId)) {
            await Promise.all([p.waitForNavigation({ waitUntil: 'networkidle0' }), f.evaluate((x) => x.submit())]);
            return true;
        }
    }
    return false;
}

const RULE = `${STAMP}_DIARIA_${RUN}`;

CTS['CT-17'] = async () => {
    begin('CT-17', 'Regras de Agendamento');
    await login('admin');
    const sid = state.scripts.contar_linhas_arquivo;
    await go('/schedules/form');
    await expectText('Nova regra: escolha do script em lista com busca, como no disparo (CR-017c)', 'Buscar script', 'contar_linhas_arquivo');
    await snap('Nova regra: escolha do script', { full: true });
    await clickText('a.sss-choice', 'contar_linhas_arquivo', { navigate: true });
    const envsRegra = await page.$$eval('a.sss-choice', (as) => as.length);
    check('Nova regra: ambientes em lista clicável', envsRegra === 5, envsRegra + ' ambiente(s)');
    await snap('Nova regra: escolha do ambiente');
    await go(`/schedules/form?script_id=${sid}&environment=GFPREPROD`);
    await fill('#field-recurrence_type', 'CRON');
    await fill('#field-cron_expression', '61 * * * *');
    await fill('[name="name"]', RULE + '_CRON');
    await fill('[name="p_caminho_arquivo"]', FILE_CLIENTES);
    await submit('/schedules/save');
    check('CRON inválido recusado com explicação', (await errorOf('cron_expression')) !== '', await errorOf('cron_expression'));
    await go(`/schedules/form?script_id=${sid}&environment=GFPREPROD`);
    await fill('#field-recurrence_type', 'CRON');
    await fill('#field-cron_expression', '0 0 31 2 *');
    await fill('[name="name"]', RULE + '_CRON');
    await fill('[name="p_caminho_arquivo"]', FILE_CLIENTES);
    await submit('/schedules/save');
    check('Data inexistente (31/02 no CRON) recusada com explicação', (await errorOf('cron_expression')) !== '', await errorOf('cron_expression'));
    // regra diaria real, com a primeira execucao em poucos minutos (o agente cria o ticket)
    await go(`/schedules/form?script_id=${sid}&environment=GFPREPROD`);
    const hora = hhmm(4);
    await fill('[name="name"]', RULE);
    await fill('#field-recurrence_type', 'DAILY');
    await fill('#field-run_time', hora);
    await fill('#field-start_date', localIso(1));
    await fill('[name="p_caminho_arquivo"]', FILE_CLIENTES);
    await sleep(2500);
    await expectText('Prévia das próximas execuções coerente com a regra', `às ${hora}`);
    await snap('Edição de regra com prévia', { full: true });
    await submit('/schedules/save');
    await expectText('Regra salva com sucesso', 'Regra de agendamento salva com sucesso.');
    await go(`/schedules/index?name=${RULE}`);
    const ruleId = await page.$$eval('table tbody tr a', (as, n) => {
        const a = as.find((x) => x.closest('tr').innerText.includes(n) && /\/schedules\/form\/\d+/.test(x.getAttribute('href')));
        return a ? parseInt(a.getAttribute('href').match(/form\/(\d+)/)[1], 10) : null;
    }, RULE);
    state.rule = { id: ruleId, name: RULE, hora };
    saveState();
    check(`Regra ${RULE} gravada (diária às ${hora})`, !!ruleId, '#' + ruleId);
    await go('/schedules/index');
    const envOpts = await page.$$eval('select[name="environment"] option', (os) => os.map((o) => o.innerText.trim()));
    check('Filtro de ambiente das regras em lista, não em texto livre (CR-018b)',
        envOpts.includes('Todos') && envOpts.includes('GFPREPROD'), envOpts.join(', '));
    await snap('Lista de regras de agendamento', { full: true });
    await go(`/schedules/index?name=${RULE}`);
    await clickText('button', 'Pausar');
    await expectText('Confirmação de pausa', 'Pausar');
    await snap('Confirmação de pausa');
    await confirmModal();
    await expectText('Pausar: mensagem e situação Pausado', `Regra ${RULE} pausada.`, 'Pausado');
    await go(`/schedules/index?name=${RULE}`);
    await clickText('button', 'Retomar');
    await confirmModal();
    await expectText('Retomar recalcula a próxima execução', `Regra ${RULE} retomada.`);
};

CTS['CT-18'] = async () => {
    begin('CT-18', 'Agenda dos próximos 7 dias');
    await login('admin');
    await go('/schedules/agenda');
    await expectText('Agenda com a regra ativa, recorrência em palavras e o aviso de previsão',
        state.rule.name, 'Regras pausadas não aparecem aqui.');
    await snap('Agenda dos próximos 7 dias', { full: true });
    const ok = await clickText('a', state.rule.name, { navigate: true });
    check('O nome da regra leva ao formulário dela', ok && page.url().includes(`/schedules/form/${state.rule.id}`), page.url().replace(BASE_URL, ''));
    await login('op.prod');
    const st = await go('/schedules/agenda');
    check('op.prod: acesso negado (403)', st === 403, 'status ' + st);
    // execucao real criada pela regra: o agente desdobra a regra no horario e gera o ticket
    await login('admin');
    const fim = Date.now() + 8 * 60000;
    let linha = '';
    while (Date.now() < fim) {
        await go('/tickets/index?source=agendamento');
        linha = await page.$$eval('table tbody tr', (trs) => (trs[0] ? trs[0].innerText : ''));
        if (linha.includes('contar_linhas_arquivo') && linha.includes('agend.')) break;
        await sleep(15000);
    }
    check(`Ticket criado pela regra às ${state.rule.hora} aparece com o selo "agend."`, linha.includes('agend.'), linha.replace(/\s+/g, ' '));
    await snap('Ticket criado pela regra de agendamento (selo agend.)');
};

CTS['CT-19'] = async () => {
    begin('CT-19', 'Auditoria: trilha, filtros e exportação CSV');
    await login('admin');
    await go('/audit/index');
    await expectText('Trilha com o período padrão', 'Auditoria');
    check('Auditoria sem as abas: Agentes tem item próprio no menu (CR-017c)', await page.$('.nav-tabs') === null);
    await snap('Trilha de auditoria', { full: true });
    await go('/audit/index?action=TICKET_CANCEL');
    await expectText('Cancelamentos do CT-08 como TICKET_CANCEL, um por pedido', 'TICKET_CANCEL', 'sinalizado');
    await expectText('Ação e entidade com nomes simples, o código ao lado (CR-018b)', 'Cancelamento de ticket', 'Tickets');
    const opAcoes = await page.$$eval('select[name="action"] option', (os) => os.map((o) => o.innerText.trim()));
    check('Filtro de ação com os nomes simples', opAcoes.includes('Cancelamento de ticket') && !opAcoes.includes('TICKET_CANCEL'),
        opAcoes.slice(0, 6).join(', ') + '…');
    await snap('Filtro por ação TICKET_CANCEL', { full: true });
    const d = new Date(Date.now() - 120 * 86400000);
    const de = d.toISOString().slice(0, 10);
    await go(`/audit/index?date_from=${de}`);
    await expectText('Período acima de 90 dias sem filtro seletivo é recusado', 'Corrija os filtros destacados.', 'O período máximo é de 90 dias.');
    await snap('Período acima do limite');
    await go(`/audit/index?date_from=${de}&actor=admin`);
    await expectNoText('Com o ator informado, o período longo é aceito', 'Corrija os filtros destacados.');
    await go('/audit/index');
    const csv = await page.evaluate(async () => {
        const f = document.querySelector('form[action*="/audit/export"]');
        const r = await fetch(f.action, { method: 'POST', body: new FormData(f), credentials: 'same-origin' });
        const buf = await r.arrayBuffer();
        return { status: r.status, cd: r.headers.get('content-disposition'), ct: r.headers.get('content-type'),
            head: new TextDecoder('utf-8').decode(buf.slice(0, 300)) };
    });
    check('CSV: nome auditoria_AAAAMMDD_HHMMSS.csv', /auditoria_\d{8}_\d{6}\.csv/.test(csv.cd || ''), csv.cd);
    check('CSV: separador ; e cabeçalho em português', (csv.head || '').includes(';') && /Data|Ator|Ação/.test(csv.head), (csv.head || '').split('\n')[0]);
    const codigoCsv = ((csv.head || '').match(
        /;"?(LOGIN_OK|LOGIN_FAILED|LOGIN_LOCKED|LOGOUT|TICKET_CREATE|TICKET_CANCEL|TICKET_RERUN|CREATE|UPDATE|DEACTIVATE|PERM_UPDATE|SCHEDULE_PAUSE|AGENT_START|AGENT_STOP|PURGE|AUDIT_EXPORT|SCHEMA_MIGRATE|OUTPUT_DOWNLOAD|UPLOAD_FILE|UPLOAD_MKDIR|UPLOAD_DOWNLOAD|UPLOAD_DELETE|SCRIPT_FILE_UPLOAD|SCRIPT_FILE_MKDIR|SCRIPT_FILE_DOWNLOAD|SCRIPT_FILE_DELETE|SCRIPT_FILE_RESTORE)"?;/) || [])[1];
    check('CSV continua com os códigos das ações (CR-018b muda só a tela)', !!codigoCsv, codigoCsv || 'nenhum código na primeira linha');
    await go('/audit/index?action=AUDIT_EXPORT');
    await expectText('A exportação aparece na trilha como AUDIT_EXPORT, com filtros e linhas', 'AUDIT_EXPORT', 'linhas');
    await snap('Exportação registrada na trilha');
};

CTS['CT-20'] = async () => {
    begin('CT-20', 'Painel de agentes');
    await login('admin');
    await go('/audit/agents');
    // CR-026: o agente nao tem mais lista de interpretadores; o cartao mostra a pasta base dos scripts.
    const agentNames = Array.from(new Set(Object.values(AGENT_BY_ENV).concat([AGENT_ID]))).sort();
    await expectText(`Agentes reais (${agentNames.join(', ')}) com saúde, heartbeat, 5 ambientes e pasta base`,
        ...agentNames, 'GFPREPROD', 'CLONE2', 'CLONE1', 'CLONE6', 'CLONE7', 'Pasta base dos scripts');
    await expectText('Legenda de saúde e limiares', 'Legenda');
    check('Título Agentes e item Agentes ativo no menu (CR-017c)', await page.evaluate(() =>
        document.querySelector('h1').innerText.trim() === 'Agentes' &&
        Array.from(document.querySelectorAll('.sss-nav-link[aria-current="page"]')).some((a) => a.innerText.includes('Agentes'))));
    await sleep(17000);
    await expectText('A tela se atualiza sozinha ("Atualizado às …")', 'Atualizado às');
    await snap('Painel de agentes', { full: true });
    note(agentNames.length > 1
        ? `Há ${agentNames.length} agentes reais, com o vínculo de Agentes por Ambiente (${Object.entries(AGENT_BY_ENV).map(([e, a]) => a + ' = ' + e).join(', ')}); os estados Atrasado, Em risco e Offline do manual vinham de agentes simulados pelo FAKE.`
        : 'Há um único agente real; os estados Atrasado, Em risco e Offline do manual vinham de agentes simulados pelo FAKE.');
};

CTS['CT-21'] = async () => {
    begin('CT-21', 'Controle de acesso direto pela URL');
    await login('op.prod');
    for (const p of ['/admin_users/index', '/audit/index', '/schedules/agenda', '/admin_profiles/who_can']) {
        const st = await go(p);
        check(`op.prod em ${p}: acesso negado (403)`, st === 403 && (await has('Você não tem permissão para abrir esta página.')), 'status ' + st);
    }
    await login(USR_RESTRITO);
    const st404 = await go(`/tickets/detail/${state.tickets.ok_prod}`);
    check(`${USR_RESTRITO} no ticket #${state.tickets.ok_prod} (CLONE2, fora do escopo): 404`, st404 === 404, 'status ' + st404);
    await snap('Erro 404 em ticket fora do escopo');
    await go('/default/permissions');
    const html = await page.content();
    check(`Telas de consulta não vazam o catálogo (nem CLONE1/CLONE2 no HTML do ${USR_RESTRITO})`, !html.includes('CLONE2') && !html.includes('CLONE1'));
    await login('consulta');
    const stc = await go('/tickets/catalog');
    check('consulta em /tickets/catalog: 403', stc === 403, 'status ' + stc);
    await clearCookies();
    await go('/default/login?next=https://exemplo.invalido');
    await page.type('#field-login', USR_RESTRITO);
    await page.type('#field-password', passOf(USR_RESTRITO));
    await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }), page.click('form button[type="submit"]')]);
    check('Login com next externo abre o Painel inicial, nunca o site externo', page.url().startsWith(BASE_URL), page.url());
};

CTS['CT-22'] = async () => {
    begin('CT-22', 'Tema escuro e uso em celular');
    await login('admin');
    await setViewport('dark');
    await go(`/tickets/detail/${state.tickets.ct05}`);
    await snap('Tema escuro (detalhe do ticket)', { full: true });
    await go(`/tickets/history/${state.scripts.contar_linhas_arquivo}`);
    await snap('Tema escuro (histórico com gráfico)', { full: true });
    await setViewport('mobile');
    await go('/default/index');
    let largura = await page.evaluate(() => document.documentElement.scrollWidth);
    check('360 px: painel inicial sem rolagem horizontal', largura <= 360, largura + ' px');
    await snap('Painel inicial em 360 px', { full: true });
    await login(USR_RESTRITO);
    await go('/tickets/catalog');
    largura = await page.evaluate(() => document.documentElement.scrollWidth);
    check('360 px: Rodar um script sem rolagem horizontal', largura <= 360, largura + ' px');
    await snap('Rodar um script em 360 px', { full: true });
    await setViewport('desktop');
};

CTS['CT-23'] = async () => {
    begin('CT-23', 'Quadro Registro: quem criou e quem alterou');
    await login('admin');
    const roPrf = await idFromList('/admin_profiles/index?name=CONSULTA', 'CONSULTA', '/admin_profiles/form/');
    await go(`/admin_profiles/form/${roPrf}`);
    let r1 = await registroTexto();
    let registroDesc = 'Perfil do seed: criado pelo Sistema (instalação) e nunca alterado';
    let snapDesc = 'Perfil nunca alterado';
    note('CONSULTA no lugar do perfil de operador do manual: a matriz do OPERADOR é alterada pelo CT-25 (MANAGE_USERS concedida e retirada), o que atualiza a última alteração do perfil.');
    if (!r1.includes('Nunca alterado')) {
        for (const envName of ['CLONE2', 'CLONE1', 'CLONE6', 'CLONE7']) {
            const eid = await idFromList(`/admin_environments/index?name=${envName}`, envName, '/admin_environments/form/');
            if (!eid) continue;
            await go(`/admin_environments/form/${eid}`);
            const rEnv = await registroTexto();
            if (rEnv.includes('Sistema') && rEnv.includes('Nunca alterado')) {
                r1 = rEnv;
                registroDesc = `Registro do seed (${envName}): criado pelo Sistema (instalação) e nunca alterado`;
                snapDesc = `Registro do seed nunca alterado (${envName})`;
                note(`O perfil CONSULTA já havia sido alterado na instalação; quadro Registro inalterado conferido no ambiente do seed ${envName}.`);
                break;
            }
        }
    }
    check(registroDesc, r1.includes('Sistema') && r1.includes('Nunca alterado'), r1);
    await snap(snapDesc, { selector: 'section[aria-labelledby="title-record"]' });
    if (state.envNovo) {
        await go(`/admin_environments/form/${state.envNovo}`);
        const r2 = await registroTexto();
        check('Ambiente alterado pela tela: última alteração por admin', r2.includes('por admin'), r2);
        await snap('Ambiente alterado pela tela', { selector: 'section[aria-labelledby="title-record"]' });
    }
    await go(`/tickets/detail/${state.tickets.ok_prod}`);
    const r3 = await registroTexto();
    check(`Ticket: criado por op.prod; última alteração pelo agente que finalizou (${agentOf('CLONE2')}, o do CLONE2)`,
        r3.includes('op.prod') && r3.includes(agentOf('CLONE2')), r3);
    await snap('Quadro Registro no detalhe do ticket', { selector: 'section[aria-labelledby="title-record"]' });
    await go('/admin_environments/form');
    check('Inclusão não mostra o quadro Registro', !(await registroTexto()));
};

CTS['CT-24'] = async () => {
    begin('CT-24', 'Robustez do scheduler na interface');
    await login('admin');
    const tentativas = [['ct24_a', '(a|a)*b', false], ['ct24_b', '^(\\w|\\d)+$', false], [`ct24_valor_${RUN}`, '^\\d+(\\.\\d{1,2})?$', true]];
    for (const [code, rx, aceita] of tentativas) {
        await go('/admin_parameters/form');
        await fill('#field-code', code);
        await fill('#field-label', 'Teste de regex ' + code);
        await fill('#field-component_type', 'TEXT');
        await fill('#field-validation_regex', rx);
        await submit('/admin_parameters/save');
        if (aceita) {
            await expectText(`Regex ${rx} aceita`, 'Parâmetro salvo com sucesso.');
        } else {
            const e = await errorOf('validation_regex');
            check(`Regex ${rx} recusada no campo`, e.includes('A expressão regular foi recusada'), e);
            if (code === 'ct24_a') await snap('Regex recusada no Dicionário de Parâmetros');
        }
    }
    await go(`/admin_parameters/form/${state.prmSigiloso}`);
    await page.$eval('[name="sensitive"]', (e) => { if (e.type === 'checkbox') e.checked = false; else e.value = 'N'; });
    await submit('/admin_parameters/save');
    await expectText('Sigiloso não volta atrás', 'Um parâmetro sigiloso não pode deixar de ser sigiloso');
    // data alem de 366 dias no disparo
    await go(`/tickets/new?script_id=${state.scripts.contar_linhas_arquivo}&environment=GFPREPROD`);
    await fill('[name="p_caminho_arquivo"]', FILE_CLIENTES);
    await fill('#field-scheduled_at', localIso(400 * 1440));
    await page.$eval('#form-ticket', (f) => f.submit());
    await page.waitForNavigation({ waitUntil: 'networkidle0' });
    check('Data além de 366 dias recusada no campo Agendar para', (await errorOf('scheduled_at')).includes('Escolha uma data até') ||
        (await has('Escolha uma data até')), await errorOf('scheduled_at'));
    // conflito de pausa em duas abas
    await go(`/schedules/index?name=${state.rule.name}`);
    const page2 = await browser.newPage();
    await page2.setCookie(...(await page.cookies()));
    await page2.goto(`${BASE_URL}/schedules/index?name=${state.rule.name}`, { waitUntil: 'networkidle0' });
    await page.bringToFront();
    await ruleAction(page, 'pause', state.rule.id);
    await expectText('Primeira aba: regra pausada', `Regra ${state.rule.name} pausada.`);
    await page2.bringToFront();
    await ruleAction(page2, 'pause', state.rule.id);
    const t2 = await page2.evaluate(() => document.body.innerText);
    check('Segunda aba: "A regra já está pausada."', t2.includes('A regra já está pausada.'));
    await page2.close();
    await page.bringToFront();
    await go(`/schedules/form/${state.rule.id}`);
    await expectText('Formulário da regra pausada mostra quem pausou e o motivo', 'Pausado manualmente', 'admin');
    await go(`/schedules/index?name=${state.rule.name}`);
    await ruleAction(page, 'resume', state.rule.id);
    await expectText('Regra retomada ao final', `Regra ${state.rule.name} retomada.`);
    note(`Responsável inativo: no DEV as regras são do admin (o ${USR_RESTRITO} não tem Regras de Agendamento), então o cenário do manual não se aplica sem mudar permissões; coberto pelos testes automatizados.`);
    note(`Caminho relativo (CR-023): os 14 scripts do seed são cadastrados como utilitarios/<arquivo> e o agente os junta à pasta base (${SCRIPT_BASE.replace(APP + '/', '')}); link simbólico continua aceito (CR-011), com o arquivo real executado.`);
    // quadro Registro por perfil
    await login('consulta');
    await go(`/tickets/detail/${state.tickets.ok_prod}`);
    const rc = await registroTexto();
    check('consulta: o criador aparece como "outra pessoa"', rc.includes('outra pessoa') && !rc.includes('op.prod'), rc);
    await snap('Quadro Registro visto pelo perfil consulta', { selector: 'section[aria-labelledby="title-record"]' });
    await login('op.prod');
    await go(`/tickets/detail/${state.tickets.ok_prod}`);
    const rp = await registroTexto();
    check('op.prod: "por você"', rp.includes('você'), rp);
    await login('admin');
    await go('/audit/agents');
    await snap('Quadros de atenção da tela de agentes', { full: true });
};

CTS['CT-25'] = async () => {
    begin('CT-25', 'Correções da auditoria final');
    await login('admin');
    const prodPrf = await idFromList('/admin_profiles/index?name=OPERADOR', 'OPERADOR', '/admin_profiles/form/');
    const toggleFunc = async (code) => {
        await go(`/admin_profiles/matrix/${prodPrf}`);
        await page.evaluate((c) => {
            const box = Array.from(document.querySelectorAll('input[name="funcs"]'))
                .find((i) => (i.closest('label, li, tr, div') || i.parentElement).innerText.includes(c));
            if (box) box.click();
        }, code);
        await page.$eval('form[action*="save_matrix"]', (f) => f.submit());
        await page.waitForNavigation({ waitUntil: 'networkidle0' });
    };
    await toggleFunc('MANAGE_USERS');
    await expectText('Permissões salvas: +MANAGE_USERS', 'Permissões salvas: +MANAGE_USERS');
    await login('op.prod');
    const admId = state.users.admin;
    await go(`/admin_users/form/${state.users.op_prod}`);
    const opcoes = await page.$$eval('#field-profile_id option', (os) => os.map((o) => o.innerText));
    check('op.prod não vê ADMINISTRADOR entre os perfis', !opcoes.some((o) => o.includes('ADMINISTRADOR')), opcoes.join(', '));
    await go(`/admin_users/form/${admId}`);
    await fill('#field-password', 'NovaSenhaRecusada123!');
    await fill('#field-confirmation', 'NovaSenhaRecusada123!');
    await clickText('button', 'Redefinir senha');
    await confirmModal();
    await expectText('Redefinir a senha do admin é recusado para quem não é administrador',
        'Só um administrador pode alterar um usuário administrador');
    await snap('Redefinição de senha de administrador recusada');
    await login('admin');
    await toggleFunc('MANAGE_USERS');
    await expectText('Permissão removida ao final: -MANAGE_USERS', 'Permissões salvas: -MANAGE_USERS');
    await go('/admin_parameters/form');
    await fill('#field-code', 'ct25_largo');
    await fill('#field-label', 'Regex larga');
    await fill('#field-component_type', 'TEXT');
    await fill('#field-validation_regex', '\\w{0,100}\\w{0,100}\\w{0,100}x');
    await submit('/admin_parameters/save');
    const e = await errorOf('validation_regex');
    check('Regex com mais de 2 quantificadores largos é recusada', e.includes('quantificadores'), e);
    note('O campo SHA-256 do script foi retirado pelo CR-011 (20/10); o item E4 do manual não se aplica mais.');
    await login('consulta');
    await go(`/tickets/detail/${state.tickets.ok_prod}`);
    await expectText('Cabeçalho do ticket: "solicitado por outra pessoa"', 'solicitado por outra pessoa');
    await expectNoText('Nenhum login de terceiros no detalhe', 'op.prod');
    await snap('Solicitante mascarado para o perfil consulta');
    // Sair encerra a sessao em todos os navegadores
    const ctx2 = await browser.createBrowserContext();
    const p2 = await ctx2.newPage();
    await p2.goto(`${BASE_URL}/default/login`, { waitUntil: 'networkidle0' });
    await p2.type('#field-login', 'op.prod');
    await p2.type('#field-password', passOf('op.prod'));
    await Promise.all([p2.waitForNavigation({ waitUntil: 'networkidle0' }), p2.click('form button[type="submit"]')]);
    await login('op.prod');
    await clickText('form[action*="/default/logout"] button', 'Sair', { navigate: true });
    await expectText('Primeiro navegador: "Você saiu do sistema."', 'Você saiu do sistema.');
    await p2.goto(`${BASE_URL}/tickets/index`, { waitUntil: 'networkidle0' });
    const t2 = await p2.evaluate(() => document.body.innerText);
    check('Segundo navegador volta ao login com "Seu acesso mudou e a sessão foi encerrada."',
        t2.includes('Seu acesso mudou e a sessão foi encerrada.'), p2.url().replace(BASE_URL, ''));
    await ctx2.close();
};

// Homologacao do script pela tela: marca so os ambientes pedidos e salva (como o usuario, sem o modal).
async function setHomologation(scriptId, names) {
    await go(`/admin_scripts/homologation/${scriptId}`);
    await page.evaluate((wanted) => {
        for (const box of document.querySelectorAll('input[name="environments"]')) {
            box.checked = wanted.includes(box.getAttribute('data-name'));
        }
    }, names);
    await page.$eval('form[action*="save_homologation"]', (f) => f.submit());
    await page.waitForNavigation({ waitUntil: 'networkidle0' });
}

// Marca ou desmarca uma funcionalidade na matriz do perfil e salva.
async function toggleProfileFeature(profileId, code) {
    await go(`/admin_profiles/matrix/${profileId}`);
    await page.evaluate((c) => {
        const box = Array.from(document.querySelectorAll('input[name="funcs"]'))
            .find((i) => (i.closest('label, li, tr, div') || i.parentElement).innerText.includes(c));
        if (box) box.click();
    }, code);
    await page.$eval('form[action*="save_matrix"]', (f) => f.submit());
    await page.waitForNavigation({ waitUntil: 'networkidle0' });
}

CTS['CT-26'] = async () => {
    begin('CT-26', 'CR-017: menu de tickets e um ambiente só');
    const todos = ['CLONE1', 'CLONE2', 'CLONE6', 'CLONE7', 'GFPREPROD'];
    const sid = state.scripts.limpar_linhas_vazias;
    // (1) quem só dispara (sem Consultar Logs) continua com o item Tickets no menu
    await login('admin');
    const hml = await restritoProfileId();
    await toggleProfileFeature(hml, 'VIEW_LOGS');
    await expectText(`${PRF_RESTRITO} sem VIEW_LOGS (temporário)`, 'Permissões salvas: -VIEW_LOGS');
    await login(USR_RESTRITO);
    await go('/default/index');
    await expectText('Só com Rodar Scripts: o item Tickets continua no menu (CR-017a)', 'Tickets', 'Rodar um script');
    await snap('Menu de quem só dispara scripts');
    await clickText('.sss-nav-link', 'Tickets', { navigate: true });
    const linhas = await page.$$eval('table tbody tr', (trs) => trs.map((t) => t.innerText));
    check('A lista mostra só os tickets do próprio usuário', page.url().includes('/tickets/index') &&
        linhas.length > 0 && !linhas.some((l) => l.includes('op.prod')), linhas.length + ' linha(s)');
    await login('admin');
    await toggleProfileFeature(hml, 'VIEW_LOGS');
    await expectText(`VIEW_LOGS devolvido ao ${PRF_RESTRITO}`, 'Permissões salvas: +VIEW_LOGS');
    // (2) script liberado num ambiente só: disparo e nova regra vão direto ao formulário
    await setHomologation(sid, ['GFPREPROD']);
    await go(`/tickets/new?script_id=${sid}`);
    check('Disparo com um ambiente só abre direto nas perguntas (CR-017b)',
        await page.$('#form-ticket') !== null && !(await has('Trocar ambiente')), page.url().replace(BASE_URL, ''));
    await snap('Disparo direto nas perguntas (um ambiente só)', { full: true });
    await go(`/schedules/form?script_id=${sid}`);
    check('Nova regra com um ambiente só abre direto na recorrência (CR-017c)', await page.$('#form-schedule') !== null);
    // Desfaz: homologação do limpar_linhas_vazias de volta nos 5 ambientes
    await setHomologation(sid, todos);
    await go(`/admin_scripts/homologation/${sid}`);
    const marcados = await page.$$eval('input[name="environments"]:checked', (bs) => bs.map((b) => b.getAttribute('data-name')));
    check('Homologação do limpar_linhas_vazias restaurada nos 5 ambientes', sameSet(marcados, todos), marcados.join(', '));
    note(`As mudanças temporárias (VIEW_LOGS do ${PRF_RESTRITO} e a homologação do limpar_linhas_vazias) foram desfeitas no próprio CT e ficam na auditoria.`);
};

// Cancela pelo detail o ticket esperando (botao Cancelar este pedido e confirmacao).
async function cancelWaiting(id) {
    await go(`/tickets/detail/${id}`);
    const ok = await clickText('button', 'Cancelar este pedido');
    if (ok) await confirmModal();
    return ok && (await has('Cancelado'));
}

// Tempo de abertura de uma tela (mediana de 3 aberturas, em ms).
async function openTime(p) {
    const times = [];
    for (let i = 0; i < 3; i++) {
        const t0 = Date.now();
        await go(p);
        times.push(Date.now() - t0);
    }
    return times.sort((a, b) => a - b)[1];
}

CTS['CT-27'] = async () => {
    begin('CT-27', 'CR-018: cancelar só quem enxerga, avisos ao mudar o cadastro e desempenho');
    const sid = state.scripts.contar_linhas_arquivo;
    // (1) cancelar ticket de outra pessoa exige Consultar Tickets (VIEW_LOGS) no ambiente (CR-018a, D1)
    await login('admin');
    const doAdmin = await createTicket('contar_linhas_arquivo', 'GFPREPROD', { caminho_arquivo: FILE_CLIENTES },
        { scheduledAt: localIso(120) });
    await login(USR_RESTRITO);
    const doHml = await createTicket('contar_linhas_arquivo', 'GFPREPROD', { caminho_arquivo: FILE_CLIENTES },
        { scheduledAt: localIso(120) });
    state.tickets.ct27_admin = doAdmin;
    state.tickets.ct27_hml = doHml;
    saveState();
    check(`Tickets esperando criados: um do admin e um do ${USR_RESTRITO} (GFPREPROD, daqui a 2 horas)`, !!doAdmin && !!doHml,
        `#${doAdmin} e #${doHml}`);
    await login('admin');
    const hml = await restritoProfileId();
    await toggleProfileFeature(hml, 'VIEW_LOGS');
    await expectText(`${PRF_RESTRITO} sem Consultar Tickets (temporário)`, 'Permissões salvas: -VIEW_LOGS');
    await login(USR_RESTRITO);
    const stOutro = await go(`/tickets/detail/${doAdmin}`);
    check(`Sem Consultar Tickets, o ticket #${doAdmin} do admin não é achado (404), então não há como cancelá-lo`,
        stOutro === 404, 'status ' + stOutro);
    await snap('Ticket de outra pessoa sem Consultar Tickets: 404');
    check(`O próprio ticket #${doHml} continua cancelável com Rodar Scripts`, await cancelWaiting(doHml));
    await snap('Próprio ticket cancelado sem Consultar Tickets', { full: true });
    await login('admin');
    await toggleProfileFeature(hml, 'VIEW_LOGS');
    await expectText(`Consultar Tickets devolvido ao ${PRF_RESTRITO}`, 'Permissões salvas: +VIEW_LOGS');
    await login(USR_RESTRITO);
    const stVolta = await go(`/tickets/detail/${doAdmin}`);
    check(`Com Consultar Tickets de volta, o ${USR_RESTRITO} vê o ticket do admin e o botão Cancelar este pedido`,
        stVolta === 200 && (await has('Cancelar este pedido')), 'status ' + stVolta);
    check(`Cancelar Tickets com Consultar Tickets cancela o ticket #${doAdmin} de outra pessoa`, await cancelWaiting(doAdmin));
    // (2) aviso ao mudar parâmetro usado por regra ativa (CR-018a, D3)
    await login('admin');
    const pid = state.prmCaminho ||
        await idFromList('/admin_parameters/index?code=caminho_arquivo', 'caminho_arquivo', '/admin_parameters/form/');
    await go(`/admin_parameters/form/${pid}`);
    await expectText('Formulário do caminho_arquivo diz quantas regras ativas o usam',
        'Este parâmetro é usado por', 'regra(s) de agendamento ativa(s)');
    await snap('Parâmetro usado por regra ativa: aviso no formulário', { full: true });
    const regexAntes = await page.$eval('#field-validation_regex', (e) => e.value);
    await fill('#field-validation_regex', '^/caminho_que_nao_existe/.*$');
    await submit('/admin_parameters/save');
    await expectText('Regex que invalida a resposta da regra: salva, com o aviso da regra que vai ser pausada',
        'Parâmetro salvo com sucesso.', 'vão ser pausadas no próximo horário', state.rule.name);
    await snap('Aviso ao salvar: regra que vai ser pausada', { full: true });
    await go(`/admin_parameters/form/${pid}`);
    await fill('#field-validation_regex', regexAntes);
    await submit('/admin_parameters/save');
    await expectText('Regex desfeita: salva sem aviso', 'Parâmetro salvo com sucesso.');
    await expectNoText('Sem regra a pausar depois de desfazer', 'vão ser pausadas');
    // (3) aviso ao trocar o arquivo do script com ticket na fila (CR-018a, D3)
    const fila = await createTicket('contar_linhas_arquivo', 'GFPREPROD', { caminho_arquivo: FILE_CLIENTES },
        { scheduledAt: localIso(120) });
    state.tickets.ct27_fila = fila;
    saveState();
    const original = 'utilitarios/contar_linhas_arquivo.sh';
    await go(`/admin_scripts/form/${sid}`);
    await fill('#field-path_file', 'utilitarios/contar_linhas_arquivo_nova.sh');
    await submit('/admin_scripts/save');
    await expectText(`Troca do arquivo salva, com o aviso do ticket #${fila} na fila que vai ser recusado`,
        'Script salvo com sucesso.', `#${fila}`, 'vão ser recusados na hora de rodar');
    await snap('Aviso ao trocar o arquivo do script: tickets na fila', { full: true });
    await go(`/admin_scripts/form/${sid}`);
    await fill('#field-path_file', original);
    await submit('/admin_scripts/save');
    await go(`/admin_scripts/form/${sid}`);
    check('Arquivo original restaurado', (await page.$eval('#field-path_file', (e) => e.value)) === original);
    check(`Ticket #${fila} da fila cancelado ao final`, await cancelWaiting(fila));
    // (4) desempenho das telas de execução (CR-018c): só registro
    const tCatalog = await openTime('/tickets/catalog');
    const tPerm = await openTime('/default/permissions');
    check('Rodar um script e O que eu posso fazer abrem (tempo registrado abaixo)', tCatalog > 0 && tPerm > 0);
    note(`Tempo de abertura (mediana de 3, admin, navegador incluído): Rodar um script ${(tCatalog / 1000).toFixed(1)} s; ` +
        `O que eu posso fazer ${(tPerm / 1000).toFixed(1)} s. É só registro do CR-018c, sem limite de aprovação.`);
    note(`As mudanças temporárias (Consultar Tickets do ${PRF_RESTRITO}, regex do caminho_arquivo e arquivo do contar_linhas_arquivo) foram desfeitas no próprio CT e ficam na auditoria.`);
};

// ---------------------------------------------------------------------------------------------
// Rodada 3: CR-019 (pasta de trabalho) e CR-020 (Saidas e Entrada)
// ---------------------------------------------------------------------------------------------
// CR-023: os scripts de diagnostico sao cadastrados com caminho relativo a pasta base do agente
// (scripts_ambiente/diagnostico/ por padrao).
const DIAG = 'diagnostico';

// Grupo, Categoria e Etapa sao obrigatorios no cadastro de script (edbb563, 15/12/2026): o roteiro
// preenche os campos vazios com a classificacao propria da homologacao antes de salvar um script novo.
async function fillScriptCatalog() {
    const values = [['#field-script_group', 'HOMOLOGACAO'], ['#field-category', 'DIAGNOSTICO'], ['#field-stage', 'EXECUCAO']];
    for (const [sel, val] of values) {
        if (!(await page.$eval(sel, (e) => e.value).catch(() => ''))) await fill(sel, val);
    }
}

// Cadastra (ou reativa) um script de diagnostico pela tela, liberado so no GFPREPROD; devolve o id.
async function diagScript(name, file, description, interpreter = 'sh') {
    await login('admin');
    const find = async () => {
        await go(`/admin_scripts/index?name=${name}`);
        return page.$$eval('table tbody tr a', (as) => {
            const a = as.find((x) => /\/admin_scripts\/form\/\d+/.test(x.getAttribute('href')));
            return a ? parseInt(a.getAttribute('href').match(/form\/(\d+)/)[1], 10) : null;
        });
    };
    let sid = await find();
    if (!sid) {
        await go('/admin_scripts/form');
        await fill('#field-name', name);
        await fill('#field-description', description);
        await fill('#field-interpreter', interpreter);
        await fill('#field-path_file', file);
        await fillScriptCatalog();
        await submit('/admin_scripts/save');
        sid = await find();
    } else {
        await go(`/admin_scripts/form/${sid}`);
        // Atualiza path_file/interpreter antes de Reativar (Decisao 1A exige arquivo valido ao reativar).
        if ((await page.$eval('#field-path_file', (el) => el.value)) !== file ||
            (await page.$eval('#field-interpreter', (el) => el.value)) !== interpreter) {
            await fill('#field-path_file', file);
            await fill('#field-interpreter', interpreter);
            await submit('/admin_scripts/save');
            await go(`/admin_scripts/form/${sid}`);
        }
        if (await clickText('button', 'Reativar')) await confirmModal();
    }
    await setHomologation(sid, ['GFPREPROD']);
    return sid;
}

async function deactivateScript(sid) {
    await login('admin');
    await go(`/admin_scripts/form/${sid}`);
    if (await clickText('button', 'Desativar')) await confirmModal();
    const t = await text();
    return t.includes('desativado') || t.includes('Inativo');
}

// Disparo direto pela URL (script e ambiente ja escolhidos) e confirmacao; devolve o id do ticket.
async function runDirect(sid, env, answers, interpreter) {
    await go(`/tickets/new?script_id=${sid}&environment=${env}`);
    for (const [code, value] of Object.entries(answers || {})) {
        await fill(`[name="p_${code}"]`, value);
    }
    if (interpreter) {
        await page.$eval('#advanced-options', (d) => { d.open = true; });
        await fill('#field-interpreter', interpreter);  // CR-025
    }
    await clickText('[data-component="ticketTrigger"] [data-action="open"]', 'Criar ticket', { wait: 1500 });
    await confirmModal();
    return ticketFromUrl();
}

// fetch() de dentro da pagina aberta: uma tela que se atualiza sozinha (detalhe do ticket) pode
// recarregar no meio da chamada, o que e comum pelo tunel do 3067 (rodada 20261219_r2, CT-28).
// Nesse caso, espera a navegacao terminar e tenta de novo (ate 3 vezes).
async function evaluateStable(fn, arg) {
    for (let attempt = 1; ; attempt++) {
        try {
            return await page.evaluate(fn, arg);
        } catch (e) {
            const msg = String(e && e.message || e);
            if (attempt >= 3 || !/Execution context was destroyed|Cannot find context/.test(msg)) throw e;
            await page.waitForNavigation({ waitUntil: 'domcontentloaded', timeout: 10000 }).catch(() => {});
        }
    }
}

async function fetchInfo(url) {
    return evaluateStable(async (u) => {
        const r = await fetch(u, { credentials: 'same-origin' });
        const buf = new Uint8Array(await r.arrayBuffer());
        return { status: r.status, cd: r.headers.get('content-disposition'), ct: r.headers.get('content-type'),
            nosniff: r.headers.get('x-content-type-options'), len: buf.length, head: Array.from(buf.slice(0, 2)),
            text: new TextDecoder('utf-8').decode(buf.slice(0, 200)) };
    }, BASE_URL + url);
}

async function fetchJson(url) {
    return evaluateStable(async (u) => {
        const r = await fetch(u, { credentials: 'same-origin' });
        let data = null;
        try { data = await r.json(); } catch (e) { /* resposta nao-JSON */ }
        return { status: r.status, data };
    }, BASE_URL + url);
}

function findDirByName(baseDir, targetName) {
    if (!dfs.existsSync(baseDir)) return null;
    for (const ent of dfs.readdirSync(baseDir, { withFileTypes: true })) {
        if (!ent.isDirectory()) continue;
        const full = path.join(baseDir, ent.name);
        if (ent.name === targetName) return full;
        const nested = findDirByName(full, targetName);
        if (nested) return nested;
    }
    return null;
}

function findFileByPrefix(baseDir, prefix) {
    if (!dfs.existsSync(baseDir)) return null;
    for (const ent of dfs.readdirSync(baseDir, { withFileTypes: true })) {
        const full = path.join(baseDir, ent.name);
        if (ent.isDirectory()) {
            const nested = findFileByPrefix(full, prefix);
            if (nested) return nested;
        } else if (ent.isFile() && ent.name.startsWith(prefix)) {
            return full;
        }
    }
    return null;
}

CTS['CT-28'] = async () => {
    begin('CT-28', 'Fase 3: Saídas em disco compartilhado — navegação e download em streaming');
    const sid = await diagScript('diag_gerar_saida', path.join(DIAG, 'gerar_saida.sh'),
        'Diagnostico de Saidas (Fase 3): grava arquivos na pasta de saida em disco');
    const tid = await runDirect(sid, 'GFPREPROD', {});
    state.tickets.ct28 = tid;
    saveState();
    let t = '';
    for (let i = 0; i < 40; i++) {
        t = await ticketStatus(tid);
        if ((t.includes('Deu certo') && t.includes('Baixar')) || t.includes('Deu erro')) break;
        await sleep(3000);
    }
    check(`Ticket #${tid} (diag_gerar_saida) deu certo e a saída ficou disponível`,
        t.includes('Deu certo') && t.includes('Baixar') && t.includes('Baixar tudo (.zip)'));
    const ticketOutDir = findDirByName(path.join(APP, 'var', 'outputs', 'gfpreprod', 'diag_gerar_saida'), `ticket_${tid}`);
    check('Preservação física pós-execução no disco compartilhado (resumo.txt e detalhes/relatório de testes.csv)',
        !!(ticketOutDir && dfs.existsSync(path.join(ticketOutDir, 'resumo.txt')) &&
            dfs.existsSync(path.join(ticketOutDir, 'detalhes', 'relatório de testes.csv'))),
        ticketOutDir || 'pasta nao encontrada');
    const fTicket = await fetchInfo(`/tickets/output_file/${tid}?name=${encodeURIComponent('resumo.txt')}`);
    check('Download individual direto do detalhe do ticket: 200', fTicket.status === 200 && fTicket.nosniff === 'nosniff', `${fTicket.status}`);
    const zTicket = await fetchInfo(`/tickets/output/${tid}`);
    check('Download .zip em streaming direto do detalhe do ticket (/tickets/output): 200 PK',
        zTicket.status === 200 && zTicket.ct === 'application/zip' &&
            zTicket.head[0] === 0x50 && zTicket.head[1] === 0x4b && zTicket.nosniff === 'nosniff',
        `${zTicket.status} ${zTicket.len} bytes`);
    await login('op.prod');
    await go('/default/index');
    await expectTextCI('Item Saídas no menu do op.prod (Baixar Saídas)', 'Saídas');
    await go('/outputs/index');
    await expectText('Nível Ambientes com o GFPREPROD', 'GFPREPROD');
    await snap('Saídas: ambientes', { full: true });
    await clickText('table a', 'GFPREPROD', { navigate: true });
    await clickText('table a', 'diag_gerar_saida', { navigate: true });
    const hoje = new Date();
    const diaBr = `${String(hoje.getDate()).padStart(2, '0')}/${String(hoje.getMonth() + 1).padStart(2, '0')}/${hoje.getFullYear()}`;
    await clickText('table a', diaBr, { navigate: true });
    await expectText(`Nível Tickets com o #${tid}, solicitante mascarado`, `#${tid}`, 'outra pessoa');
    await snap('Saídas: tickets do dia', { full: true });
    await clickText('a', 'Ver arquivos', { navigate: true });
    await expectText('Arquivos em disco: resumo.txt e o csv com acento na subpasta', 'resumo.txt', 'relatório de testes.csv', 'detalhes');
    await snap('Saídas: arquivos em disco', { full: true });
    const z = await fetchInfo(`/outputs/download_zip/${tid}`);
    check('Baixar zip em streaming: application/zip, começa com PK, nosniff', z.status === 200 && z.ct === 'application/zip' &&
        z.head[0] === 0x50 && z.head[1] === 0x4b && z.nosniff === 'nosniff', `${z.status} ${z.len} bytes`);
    const f = await fetchInfo(`/outputs/download_file/${tid}?name=${encodeURIComponent('detalhes/relatório de testes.csv')}`);
    check('Baixar um arquivo: conteúdo certo e nome UTF-8', f.status === 200 && f.text.startsWith('linha;valor') &&
        /filename\*=UTF-8''relat%C3%B3rio%20de%20testes\.csv/.test(f.cd || ''), f.cd);
    check('Nome fora da pasta da saída: 404', (await fetchInfo(`/outputs/download_file/${tid}?name=..%2Fresumo.txt`)).status === 404);
    check('Ticket inexistente: 404', (await fetchInfo('/outputs/files?ticket=999999999')).status === 404);
    await login('consulta');
    check('consulta sem Baixar Saídas: 403', (await go('/outputs/index')) === 403);
    await login('admin');
    await go('/audit/index?action=OUTPUT_DOWNLOAD');
    await expectText('Auditoria: "Download de saída" do op.prod, zip e arquivo', 'Download de saída', 'op.prod',
        'zip completo', 'relatório de testes.csv');
    await snap('Auditoria dos downloads de saída', { full: true });
    check('Script de diagnóstico desativado ao final', await deactivateScript(sid));
    const slugStatus = await go('/outputs/index?environment=GFPREPROD&script=diag_gerar_saida');
    const slugTxt = await text();
    check('Fallback <slug> após desativar script: navegação histórica acessível (200)',
        slugStatus === 200 && slugTxt.includes('diag_gerar_saida') && slugTxt.includes(diaBr), `${slugStatus}`);
    note('Nenhum script do seed grava na pasta de saída: o diag_gerar_saida (scripts_ambiente/diagnostico) foi cadastrado pela tela, rodado e desativado no próprio caso.');
};

CTS['CT-29'] = async () => {
    begin('CT-29', 'Fase 2: Diretórios de Upload — cadastro administrativo, validações físicas e RBAC');
    await login('admin');
    await go('/default/index');
    await expectTextCI('Item Diretórios de Upload no menu Administração', 'Diretórios de Upload');
    await go('/admin_upload_dirs/index');
    await expectText('Tela Diretórios de Upload', 'Diretórios de Upload', 'Novo diretório');
    await snap('Diretórios de Upload: lista inicial', { full: true });
    // (1) Validacoes: codigo invalido e caminho inexistente sem permissao de escrita no pai (/)
    await go('/admin_upload_dirs/form');
    await fill('#field-code', '1_invalido');
    await fill('#field-name', 'Pasta Invalida');
    await fill('#field-path', '/caminho/que/nao/existe/sss_fase2');
    await submit('/admin_upload_dirs/save');
    await expectText('Validações de CODE POSIX (até 500 chars) e caminho sem permissão na pasta pai',
        'comece com letra maiúscula', 'O diretório não existe', 'não tem permissão de escrita na pasta pai');
    await snap('Diretórios de Upload: validação de campos e existência física', { full: true });
    // (1b) Fluxo em duas etapas (confirm_create) + CODE > 30 caracteres (ate 500)
    const confirmCode = `HOMOLOG_CONFIRM_CRIACAO_AUTOMATICA_${RUN_DATE}_${RUN}`;
    const confirmRel = `homolog_confirm_${RUN_DATE}_${RUN}`;
    const confirmDisk = path.join(SHARED_BASE, confirmRel);
    let confirmId = await idFromList(`/admin_upload_dirs/index?code=${confirmCode}`, confirmCode, '/admin_upload_dirs/form/');
    if (!confirmId) {
        if (dfs.existsSync(confirmDisk)) dfs.rmRfSync(confirmDisk);
        await go('/admin_upload_dirs/form');
        await fill('#field-code', confirmCode);
        await fill('#field-name', 'Confirmacao Criacao Automatica');
        await fill('#field-path', confirmRel);
        await page.$eval('#field-allow_upload', (e) => { e.checked = true; });
        await page.$eval('#field-allow_download', (e) => { e.checked = true; });
        await page.$eval('#field-allow_delete', (e) => { e.checked = false; });
        await submit('/admin_upload_dirs/save');
        await expectText('Pasta inexistente em caminho gravável solicita confirmação explícita antes de criar',
            'O diretório ainda não existe no servidor — confirme para criar e salvar',
            'Confirmar, criar diretório e salvar', confirmCode, `SSS_UPLOAD_${confirmCode}_DIR`);
        check('Pasta física não é criada antes da confirmação do usuário', !dfs.existsSync(confirmDisk));
        await snap('Diretórios de Upload: confirmação de criação física no servidor', { full: true });
        await Promise.all([
            page.waitForNavigation({ waitUntil: 'networkidle0' }),
            page.click('button[name="confirm_create"][value="Y"]'),
        ]);
        await expectText('Após confirmar, diretório com CODE > 30 chars é criado e salvo',
            'Diretório físico criado no servidor e cadastro de Upload salvo com sucesso.');
        const confirmMode = dfs.existsSync(confirmDisk) ? (dfs.statSync(confirmDisk).mode & 0o777) : 0;
        check('Pasta física criada no disco com permissão explícita 0750 mesmo sob umask 077 do web',
            dfs.existsSync(confirmDisk) && confirmMode === 0o750,
            confirmMode ? confirmMode.toString(8) : 'ausente');
        confirmId = await idFromList(`/admin_upload_dirs/index?code=${confirmCode}`, confirmCode, '/admin_upload_dirs/form/');
    } else {
        check('Diretório de confirmação da rodada já cadastrado (reaproveitado)', true, '#' + confirmId);
    }
    if (confirmId) {
        await go(`/admin_upload_dirs/form/${confirmId}`);
        await page.$eval('#field-active', (e) => { if (e) e.checked = false; });
        await submit('/admin_upload_dirs/save');
        await go(`/admin_upload_dirs/index?code=${confirmCode}`);
        await expectText('Diretório temporário de confirmação desativado ao final', confirmCode, 'Inativo');
    }
    // (2) Cadastro (ou reuso em rodada repetida) de CARGA_FISCAL -> carga_fiscal (relativo a var/shared)
    let dirId = await idFromList('/admin_upload_dirs/index?code=CARGA_FISCAL', 'CARGA_FISCAL', '/admin_upload_dirs/form/');
    if (!dirId) {
        await go('/admin_upload_dirs/form');
        await fill('#field-code', 'CARGA_FISCAL');
        await fill('#field-name', 'Carga Fiscal');
        await fill('#field-path', 'carga_fiscal');
        for (const fid of ['#field-allow_upload', '#field-allow_download', '#field-allow_delete']) {
            await page.$eval(fid, (e) => { e.checked = true; });
        }
        await submit('/admin_upload_dirs/save');
        // Em instalação recém-criada a pasta carga_fiscal ainda não existe: o produto pede a confirmação da
        // criação física (já evidenciada acima no diretório de confirmação) e o roteiro confirma.
        let savedMsg = 'Diretório de Upload salvo com sucesso.';
        if (await page.$('button[name="confirm_create"][value="Y"]')) {
            note('var/shared/carga_fiscal inexistente nesta instalação: criação física confirmada na tela.');
            await Promise.all([
                page.waitForNavigation({ waitUntil: 'networkidle0' }),
                page.click('button[name="confirm_create"][value="Y"]'),
            ]);
            savedMsg = 'Diretório físico criado no servidor e cadastro de Upload salvo com sucesso.';
        }
        await expectText('Cadastro salvo com sucesso', savedMsg);
        dirId = await idFromList('/admin_upload_dirs/index?code=CARGA_FISCAL', 'CARGA_FISCAL', '/admin_upload_dirs/form/');
    } else {
        await go(`/admin_upload_dirs/form/${dirId}`);
        await fill('#field-name', 'Carga Fiscal');
        await fill('#field-path', 'carga_fiscal');
        for (const fid of ['#field-allow_upload', '#field-allow_download', '#field-allow_delete', '#field-active']) {
            await page.$eval(fid, (e) => { if (e) e.checked = true; });
        }
        await submit('/admin_upload_dirs/save');
        await expectText('Alteração salva com sucesso', 'Diretório de Upload salvo com sucesso.');
    }
    state.uploadDirId = dirId;
    saveState();
    check('Diretório CARGA_FISCAL cadastrado/ativo com ID', !!dirId, dirId ? '#' + dirId : 'não encontrado');
    await go('/admin_upload_dirs/index');
    await expectText('Lista exibe CARGA_FISCAL, caminho resolvido em var/shared/carga_fiscal e operações',
        'CARGA_FISCAL', 'Carga Fiscal', 'var/shared/carga_fiscal', 'Upload, Download, Exclusão', 'Ativo');
    await snap('Diretórios de Upload: CARGA_FISCAL cadastrado', { full: true });
    // (3) Duplicidade de CODE bloqueada
    await go('/admin_upload_dirs/form');
    await fill('#field-code', 'CARGA_FISCAL');
    await fill('#field-name', 'Duplicado');
    await fill('#field-path', 'carga_fiscal');
    await submit('/admin_upload_dirs/save');
    await expectText('Código duplicado recusado com mensagem clara',
        'Já existe um diretório de Upload cadastrado com este código.');
    // (4) Edicao e quadro Registro
    await go(`/admin_upload_dirs/form/${dirId}`);
    await expectText('Formulário de edição exibe código e quadro Registro', 'CARGA_FISCAL', 'Registro', 'Criado em');
    await snap('Diretórios de Upload: edição e quadro Registro', { full: true });
    // (5) RBAC: op.prod e consulta sem MANAGE_UPLOAD_DIRS recebem 403
    await login('op.prod');
    check('op.prod sem MANAGE_UPLOAD_DIRS: 403', (await go('/admin_upload_dirs/index')) === 403);
    await login('consulta');
    check('consulta sem MANAGE_UPLOAD_DIRS: 403', (await go('/admin_upload_dirs/index')) === 403);
    // (6) Auditoria
    await login('admin');
    await go('/audit/index');
    await expectText('Auditoria registra inclusão/alteração em Diretórios de Upload', 'CARGA_FISCAL');
    note('O cadastro administrativo valida CODE POSIX (^[A-Z][A-Z0-9_]{1,499}$), resolve caminhos relativos contra [storage] shared_base_dir (var/shared), permite confirmar a criação física quando inexistente e exige permissões de SO antes de salvar.');
};

CTS['CT-30'] = async () => {
    begin('CT-30', 'Fase 1/2: pasta de trabalho persistente (SSS_WORK_DIR) e sss_context.env (0600)');
    const sid = await diagScript('diag_pasta_trabalho', path.join(DIAG, 'pasta_trabalho.sh'),
        'Diagnostico Fase 2: valida SSS_WORK_DIR persistente e sss_context.env (0600)');
    const tid = await runDirect(sid, 'GFPREPROD', {});
    state.tickets.ct30 = tid;
    saveState();
    const fim = await waitStatus(tid, ['Deu certo', 'Deu erro'], 120);
    await sleep(3000);
    await go(`/tickets/detail/${tid}`);
    check(`Ticket #${tid} (diag_pasta_trabalho) deu certo`, fim.includes('Deu certo'));
    await expectText('Log: SSS_WORK_DIR unificado em works/ticket_<id> e HOME em exec/',
        'Pasta de trabalho:', `works/ticket_${tid}`, 'HOME:', `works/ticket_${tid}/exec`);
    await snap('Log do ticket com SSS_WORK_DIR persistente', { full: true });
    const ticketWork = path.join(WORKS_DIR, `ticket_${tid}`);
    const ctxFile = path.join(ticketWork, 'sss_context.env');
    const ctxText = dfs.existsSync(ctxFile) ? dfs.readFileSync(ctxFile, 'utf8') : '';
    check('SSS_WORK_DIR preservado no disco após conclusão com diagnostico.txt e sub/arquivo.txt',
        dfs.existsSync(ticketWork) && dfs.existsSync(path.join(ticketWork, 'diagnostico.txt')) &&
        dfs.existsSync(path.join(ticketWork, 'sub', 'arquivo.txt')),
        ticketWork.replace(APP, ''));
    const diagMode = dfs.existsSync(path.join(ticketWork, 'diagnostico.txt'))
        ? (dfs.statSync(path.join(ticketWork, 'diagnostico.txt')).mode & 0o777) : 0;
    check('Arquivo criado pelo script em SSS_WORK_DIR respeita child_umask = 0027 (modo 0640)',
        diagMode === 0o640, diagMode ? diagMode.toString(8) : 'ausente');
    check('sss_context.env preservado com permissão 0600, SSS_TICKET_ID/SSS_WORK_DIR e sem variáveis legadas',
        dfs.existsSync(ctxFile) && (dfs.statSync(ctxFile).mode & 0o777) === 0o600 &&
        (ctxText.includes(`SSS_TICKET_ID=${tid}\n`) || ctxText.includes(`SSS_TICKET_ID='${tid}'`)) &&
        ctxText.includes('SSS_WORK_DIR=') &&
        !ctxText.includes('SSS_INPUT_DIR=') && !ctxText.includes('SSS_FILES_INPUTS_DIR='),
        ctxFile.replace(APP, ''));
    check('Script de diagnóstico desativado ao final', await deactivateScript(sid));
    note('Na Fase 2, SSS_WORK_DIR (var/<agent_id>/works/ticket_<id>/, incluindo exec/ e sss_context.env 0600) é preservado após a conclusão do ticket e expurgado automaticamente após [storage] work_dir_retention_days (padrão 365 dias).');
};

CTS['CT-31'] = async () => {
    begin('CT-31', 'CR-023: caminho relativo à pasta base do agente');
    await login('admin');
    await go('/audit/agents');
    await sleep(1500);
    await expectText('Painel de agentes com a pasta base de cada agente', 'Pasta base dos scripts',
        SCRIPT_BASE);
    await snap('Painel de agentes com a pasta base dos scripts', { full: true });
    await go(`/tickets/detail/${state.tickets.ct05}`);
    await expectText('Ticket do CT-05: arquivo relativo e caminho executado, o real dentro da pasta base',
        'utilitarios/gerar_hash_arquivo.py', 'relativo à pasta base do agente', 'Caminho executado',
        path.join(SCRIPT_BASE, 'utilitarios', 'gerar_hash_arquivo.py'));
    await snap('Detalhe do ticket com o caminho executado', { full: true });
    const sid = await diagScript('diag_relativo_ausente', 'diagnostico/gerar_saida.sh',
        'Diagnostico do CR-023: caminho relativo para arquivo que nao existe');
    await go(`/admin_scripts/form/${sid}`);
    await fill('#field-path_file', 'diagnostico/nao_existe.sh');
    await submit('/admin_scripts/save');
    const tid = await runDirect(sid, 'GFPREPROD', {});
    state.tickets.ct31 = tid;
    saveState();
    const fim = await waitStatus(tid, ['Deu certo', 'Deu erro', 'Não conseguiu', 'Arquivo não encontrado'], 120);
    await sleep(2000);
    await go(`/tickets/detail/${tid}`);
    await expectText('Relativo para arquivo ausente: PRECHECK_FAILED, sem caminho executado',
        'não encontrou o arquivo', 'Ainda não executado');
    await expectText('Log com o motivo NOT_FOUND', 'NOT_FOUND');
    check(`Ticket #${tid} não executou (${fim})`, !fim.includes('Deu certo'), fim);
    await snap('Caminho relativo para arquivo ausente', { full: true });
    check('Script de diagnóstico desativado ao final', await deactivateScript(sid));
    note('Agente sem pasta base (NO_BASE_DIR) e link para fora da pasta base: cobertos pelos testes automatizados (o DEV tem um agente só, com pasta base).');
};

// CT-32: interpretadores do servidor homologado. Padrao: os do DEV desta maquina (pyenv e /usr/bin).
// SSS_HOM_SHEBANG (+ _VER): o #! do diagnostico/interp_py36.py; SSS_HOM_TYPED (+ _VER): caminho completo
// digitado; SSS_HOM_NAME (+ _PATH): so o nome, achado no PATH do agente; SSS_HOM_ENV_PYTHON3: o python3 do
// PATH do filho (env_builder.child_path), vazio quando nao existe (o #!/usr/bin/env python3 falha); SSS_HOM_VENV.
const HOM = {
    shebang: process.env.SSS_HOM_SHEBANG || '/home/eduardof/.pyenv/versions/3.6.0/bin/python3.6',
    shebangVer: process.env.SSS_HOM_SHEBANG_VER || '3.6.0',
    typed: process.env.SSS_HOM_TYPED || '/home/eduardof/.pyenv/versions/3.13.2/bin/python3.13',
    typedVer: process.env.SSS_HOM_TYPED_VER || '3.13.2',
    name: process.env.SSS_HOM_NAME || 'python3.12',
    namePath: process.env.SSS_HOM_NAME_PATH || '/usr/bin/python3.12',
    envPython3: process.env.SSS_HOM_ENV_PYTHON3 !== undefined ? process.env.SSS_HOM_ENV_PYTHON3 : '/usr/bin/python3',
    // 025d: virtualenv sem pip criado fora do repositorio (<python3> -m venv --without-pip ~/.sss_homolog_venv)
    venv: process.env.SSS_HOM_VENV || '/home/eduardof/.sss_homolog_venv',
};

CTS['CT-32'] = async () => {
    begin('CT-32', 'CR-025 a CR-027: interpretador do disparo, do #! e do cadastro');
    const PY36 = HOM.shebang;
    const PY313 = HOM.typed;
    const VENV = HOM.venv;
    await login('admin');
    await go('/admin_scripts/form');
    const opcoes = await page.$$eval('#field-interpreter option', (os) => os.map((o) => o.value).filter((v) => v));
    check('Cadastro com os quatro nomes de interpretador (CR-026)',
        JSON.stringify(opcoes) === JSON.stringify(['python3', 'python', 'bash', 'sh']), opcoes.join(','));
    await expectText('Ajuda do cadastro com a ordem disparo, #! e cadastro (CR-027)', 'Na execução vale, nesta ordem',
        'o interpretador informado no disparo; o #! da primeira linha', 'python e python3 servem um ao outro');
    // Diagnosticos cadastrados pela tela (so GFPREPROD)
    const py36 = await diagScript('diag_interp_py36', 'diagnostico/interp_py36.py',
        'Diagnostico do CR-026: #! do Python 3.6', 'python3');
    const info = await diagScript('diag_interp_info', 'diagnostico/interp_info.py',
        'Diagnostico do CR-026: mostra o interpretador usado', 'python3');
    const sem = await diagScript('diag_interp_sem_shebang', 'diagnostico/interp_sem_shebang.sh',
        'Diagnostico do CR-026: shell sem #!', 'sh');
    const envpy = await diagScript('diag_interp_env', 'diagnostico/interp_env.py',
        'Diagnostico do CR-026: #!/usr/bin/env python3', 'python3');
    const ausente = await diagScript('diag_interp_shebang_ausente', 'diagnostico/interp_shebang_ausente.py',
        'Diagnostico do CR-026: #! inexistente', 'python3');
    // (1) #! existente, nada digitado
    const t1 = await runDirect(py36, 'GFPREPROD', {});
    // (2) sem #!: caminho completo digitado pela tela, com a ajuda da ordem e o modal
    await go(`/tickets/new?script_id=${info}&environment=GFPREPROD`);
    const closedInitially = await page.$eval('#advanced-options', (d) => !d.open);
    check('Opções avançadas (interpretador) iniciam recolhidas no disparo', closedInitially);
    await page.click('#advanced-options > summary');
    await expectText('Campo Interpretador opcional com a ajuda da ordem (CR-027)', 'Interpretador (opcional)',
        'ele vence o #! do script', 'vale o #! da primeira linha do script e, sem ele, o cadastrado (python3)');
    await fill('#field-interpreter', PY313);
    await clickText('[data-component="ticketTrigger"] [data-action="open"]', 'Criar ticket', { wait: 1500 });
    await expectText('Confirmação mostra o interpretador informado e o comando com ele', 'Interpretador:', PY313);
    await snap('Disparo com o interpretador informado (caminho completo)');
    await confirmModal();
    const t2 = ticketFromUrl();
    // (3) so o nome, no PATH do agente; (4) nome que nao existe: pulado, vale o cadastro (CR-027);
    // (5) sem #! e sem digitado: cadastro (sh)
    const t3 = await runDirect(info, 'GFPREPROD', {}, HOM.name);
    const t4 = await runDirect(info, 'GFPREPROD', {}, 'python9.99');
    const t5 = await runDirect(sem, 'GFPREPROD', {});
    // (6) #!/usr/bin/env python3; (7) Python de virtualenv digitado (link, sem resolver)
    const t6 = await runDirect(envpy, 'GFPREPROD', {});
    const t7 = await runDirect(info, 'GFPREPROD', {}, VENV + '/bin/python3');
    // (8) CR-027: o digitado vence o #! existente; (9) #! inexistente e ignorado, vale o cadastro (python3)
    const t8 = await runDirect(py36, 'GFPREPROD', {}, PY313);
    const t9 = await runDirect(ausente, 'GFPREPROD', {});
    // (10) CR-027: digitado inexistente cai para o #! existente (Python 3.6)
    const t10 = await runDirect(py36, 'GFPREPROD', {}, 'python9.99');
    const todos = [t1, t2, t3, t4, t5, t6, t7, t8, t9, t10];
    state.tickets.ct32 = todos;
    saveState();
    const fim = [];
    for (const t of todos) {
        fim.push(await waitStatus(t, ['Deu certo', 'Deu erro', 'Não conseguiu', 'Arquivo não encontrado'], 120));
    }
    await sleep(3000);
    const casos = [
        [t1, true, ['Não informado', PY36], ['interpretador usado: ' + PY36, 'Interpretador: ' + PY36 + ' ' + HOM.shebangVer],
            `#! do Python ${HOM.shebangVer}, nada digitado`],
        [t2, true, [PY313, PY313], ['Interpretador: ' + PY313 + ' ' + HOM.typedVer],
            `sem #!, caminho completo digitado (${HOM.typedVer})`],
        [t3, true, [HOM.name, HOM.namePath], ['Interpretador: ' + HOM.namePath], 'sem #!, só o nome digitado'],
        [t4, true, ['python9.99'], ['interpretador informado nao encontrado neste servidor: python9.99',
            'interpretador usado: '], 'nome digitado que não existe: pulado, vale o cadastro (CR-027)'],
        [t5, true, ['Não informado'], ['interpretador usado: ', 'Diagnostico do CR-026: script sem #!'],
            'sem #! e sem digitado: o cadastro (sh)'],
        HOM.envPython3
            ? [t6, true, ['Não informado', '/usr/bin/env'], ['Interpretador: ' + HOM.envPython3 + ' '], '#!/usr/bin/env python3']
            : [t6, false, ['Não informado', '/usr/bin/env'], ['python3: No such file'],
                '#!/usr/bin/env python3 sem python3 no PATH do filho (child_path)'],
        [t7, true, [VENV + '/bin/python3', VENV + '/bin/python3'], ['Interpretador: ' + VENV + '/bin/python3', 'Prefixo: ' + VENV],
            'Python de virtualenv digitado (link)'],
        [t8, true, [PY313, PY313], ['interpretador usado: ' + PY313, 'Interpretador: ' + PY313 + ' ' + HOM.typedVer],
            'o digitado vence o #! existente (CR-027)'],
        [t9, true, ['Não informado'], ['#! ignorado: /nao/existe/python3', 'interpretador usado: '],
            '#! inexistente ignorado, vale o cadastro (python3)'],
        [t10, true, ['python9.99', PY36], ['interpretador informado nao encontrado neste servidor: python9.99',
            'interpretador usado: ' + PY36], 'digitado inexistente, vale o #! (CR-027)'],
    ];
    for (let i = 0; i < casos.length; i++) {
        const [t, ok, detalhe, log, nome] = casos[i];
        check(`Ticket #${t} (${nome}) ${ok ? 'deu certo' : 'não rodou'}`, ok === fim[i].includes('Deu certo'), fim[i]);
        await go(`/tickets/detail/${t}`);
        await sleep(1500);
        await expectText(`Detalhe do ticket #${t}: interpretador cadastrado, informado e usado`, 'Interpretador cadastrado',
            'Interpretador informado', 'Interpretador usado', ...detalhe);
        await expectText(`Log do ticket #${t}`, ...log);
        if (i === 0 || i === 3 || i >= 7) await snap(`Detalhe: ${nome}`, { full: true });
    }
    await go(`/tickets/new?script_id=${info}&environment=GFPREPROD`);
    await page.click('#advanced-options > summary');
    await fill('#field-interpreter', 'py thon');
    await clickText('[data-component="ticketTrigger"] [data-action="open"]', 'Criar ticket', { wait: 1500 });
    // Pelo tunel de um servidor remoto a mensagem pode passar de 1,5 s: espera por ela (ate 10 s).
    await page.waitForFunction((m) => document.body.innerText.includes(m), { timeout: 10000 },
        'Informe o caminho completo do interpretador').catch(() => {});
    await expectText('Formato inválido recusado na confirmação', 'Informe o caminho completo do interpretador');
    await go('/audit/index?action=TICKET_CREATE');
    // Detalhe longo fica recolhido em "ver mais" (<details>): le o texto completo de cada linha.
    const detalhes = await page.$$eval('.sss-audit-detail', (tds) => tds.map((td) => td.textContent).join(' | '));
    check('Auditoria do disparo com o interpretador informado (detalhe completo, em "ver mais")',
        detalhes.includes('interpretador informado: ' + PY313), detalhes.slice(0, 300));
    for (const sid of [py36, info, sem, envpy, ausente]) {
        check(`Script de diagnóstico ${sid} desativado ao final`, await deactivateScript(sid));
    }
    note(`Risco aceito pelo responsável (README §8.5): quem dispara escolhe o executável, e o digitado vence o #! (CR-027). A troca python <-> python3 do cadastro não é reproduzível aqui (o servidor tem os dois); está coberta pelos testes automatizados. Os processos filhos recebem o PATH controlado pelo env_builder.child_path (/usr/bin:/bin, /usr/local/bin, $ORACLE_HOME/bin, extra_path da tela Configurações e o diretório do Python do agente) e rodam com python_isolated = false por padrão; os casos usam os interpretadores deste servidor (#!: ${HOM.shebang}; digitado: ${HOM.typed}; nome: ${HOM.name}).`);
};

// Fase 2: Modulo Upload (100% em disco, File Explorer com breadcrumb, Nova Pasta, streaming atomico e SSS_UPLOAD_*).
CTS['CT-33'] = async () => {
    begin('CT-33', 'Fase 2: Módulo Upload — File Explorer em disco, RBAC/flags, auditoria e SSS_UPLOAD_* no script');
    const folder = `homolog_${STAMP.toLowerCase()}`;
    const local = path.join(os.tmpdir(), `remessa_${STAMP.toLowerCase()}.csv`);
    fs.writeFileSync(local, 'conta;valor\n' + '7;70\n'.repeat(500));
    const name = path.basename(local);
    const dirDisk = path.join(SHARED_BASE, 'carga_fiscal');

    // Garante dir_id de CARGA_FISCAL (do CT-29 ou da lista)
    await login('admin');
    const dirId = state.uploadDirId ||
        await idFromList('/admin_upload_dirs/index?code=CARGA_FISCAL', 'CARGA_FISCAL', '/admin_upload_dirs/form/');
    check('Diretório CARGA_FISCAL disponível para o Explorer', !!dirId, dirId ? '#' + dirId : 'ausente');

    // (1) Acesso operacional com homolog.restrito (possui UPLOAD_ACCESS)
    await login(USR_RESTRITO);
    await go('/default/index');
    await expectTextCI(`Item Upload no menu do ${USR_RESTRITO} (UPLOAD_ACCESS)`, 'Upload');
    await go(`/upload/index?dir_id=${dirId}`);
    await expectText('File Explorer exibe CARGA_FISCAL, SSS_UPLOAD_CARGA_FISCAL_DIR, Nova Pasta e Enviar arquivo',
        'Upload', 'CARGA_FISCAL', 'SSS_UPLOAD_CARGA_FISCAL_DIR', 'Nova Pasta', 'Enviar arquivo');
    check('Seletor de diretório troca automaticamente no change e existe indicador de envio',
        await page.$('#upload-dir-select[data-action="change-dir"]') !== null &&
        await page.$('[data-ref="uploadProgress"]') !== null);
    await snap('Upload: visão inicial do File Explorer (CARGA_FISCAL)', { full: true });

    // (2) Criar subpasta via modal Nova Pasta e entrar nela (Breadcrumb + Subir um nível)
    if (!dfs.existsSync(path.join(dirDisk, folder))) {
        await page.click('[data-action="open-mkdir"]');
        await sleep(400);
        await expectText('Modal Criar nova pasta aberto', 'Criar nova pasta');
        await fill('#mkdir-name', folder);
        await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
            page.click('form[action*="/upload/mkdir"] button[type="submit"]')]);
        await expectText('Subpasta criada com sucesso', `Pasta '${folder}' criada com sucesso.`);
    }
    await go(`/upload/index?dir_id=${dirId}`);
    await clickText('table a', folder, { navigate: true });
    await expectText('Dentro da subpasta: Breadcrumb e botão Subir um nível', folder, 'Subir um nível');
    await snap('Upload: navegação em subpasta com Breadcrumb e Subir um nível', { full: true });

    // (3) Upload atomico em disco + protecao contra sobrescrita + substituicao confirmada
    const sendUpload = async (replace) => {
        const input = await page.$('#upload-file-input');
        await input.uploadFile(local);
        await page.$eval('#upload-replace', (e, v) => { e.checked = v; }, replace);
        if (!replace) {
            await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
                page.click('form[action*="/upload/send"] button[type="submit"]')]);
            return;
        }
        await page.click('form[action*="/upload/send"] button[type="submit"]');
        await sleep(500);
        await expectText('Modal Confirmar sobrescrita exibido antes de substituir', 'Confirmar sobrescrita');
        await snap('Upload: confirmação modal antes de substituir arquivo');
        await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
            page.click('[data-action="confirm-replace"]')]);
    };
    const diskFile = path.join(dirDisk, folder, name);
    if (dfs.existsSync(diskFile)) dfs.rmSync(diskFile);
    await sendUpload(false);
    await expectText('Arquivo enviado com sucesso', `Arquivo '${name}' enviado com sucesso`);
    check('Arquivo gravado atomicamente no disco (0640) e subpasta (0750) sem .sss_upload_tmp.*',
        dfs.existsSync(diskFile) && (dfs.statSync(diskFile).mode & 0o777) === 0o640 &&
        (dfs.statSync(path.dirname(diskFile)).mode & 0o777) === 0o750 &&
        dfs.readFileSync(diskFile).equals(fs.readFileSync(local)) &&
        dfs.readdirSync(path.dirname(diskFile)).every((n) => !n.startsWith('.sss_upload_tmp.')),
        diskFile.replace(APP, ''));
    await snap('Upload: arquivo listado na subpasta', { full: true });

    await sendUpload(false);
    await expectText('Mesmo nome sem marcar substituir: recusado com explicação', 'já existe nesta pasta');
    await snap('Upload: proteção contra sobrescrita acidental');

    fs.writeFileSync(local, 'conta;valor;v2\n' + '8;80;ok\n'.repeat(500));
    await sendUpload(true);
    await expectText('Arquivo substituído atomicamente após confirmação modal', `Arquivo '${name}' substituído com sucesso`);
    check('Conteúdo no disco atualizado atomicamente após substituição',
        dfs.readFileSync(diskFile).equals(fs.readFileSync(local)));

    // (4) Download individual, download .zip da subpasta e bloqueio de path traversal
    const f = await fetchInfo(`/upload/download?dir_id=${dirId}&subpath=${encodeURIComponent(folder)}&name=${encodeURIComponent(name)}`);
    check('Download individual: 200, conteúdo atualizado e nosniff',
        f.status === 200 && f.text.startsWith('conta;valor;v2\n') && f.len === fs.statSync(local).size &&
        f.nosniff === 'nosniff', `${f.status} ${f.len} bytes ${f.cd}`);
    const z = await fetchInfo(`/upload/download_zip?dir_id=${dirId}&subpath=${encodeURIComponent(folder)}`);
    check('Download .zip da subpasta: 200, application/zip, começa com PK',
        z.status === 200 && z.ct === 'application/zip' && z.head[0] === 0x50 && z.head[1] === 0x4b,
        `${z.status} ${z.len} bytes`);
    const trav = await fetchInfo(`/upload/download?dir_id=${dirId}&subpath=${encodeURIComponent('../etc')}&name=passwd`);
    check('Path traversal bloqueado (400/404)', trav.status === 400 || trav.status === 404, 'status ' + trav.status);

    // (4b) Link simbolico seguro (badge, download e exclusao removendo apenas o atalho)
    const symTarget = path.join(SHARED_BASE, `homolog_symlink_target_${STAMP.toLowerCase()}.txt`);
    const symName = 'link_teste.txt';
    const symPath = path.join(dirDisk, folder, symName);
    dfs.writeFileSync(symTarget, 'conteudo-alvo-symlink-homolog\n');
    dfs.symlinkSync(symTarget, symPath);
    await go(`/upload/index?dir_id=${dirId}&subpath=${encodeURIComponent(folder)}`);
    await expectText('File Explorer exibe link simbólico com o selo Link simbólico', symName, 'Link simbólico');
    const symDl = await fetchInfo(`/upload/download?dir_id=${dirId}&subpath=${encodeURIComponent(folder)}&name=${encodeURIComponent(symName)}`);
    check('Download de link simbólico entrega o conteúdo do alvo (200)',
        symDl.status === 200 && symDl.text.startsWith('conteudo-alvo-symlink-homolog'),
        `${symDl.status} ${symDl.len} bytes`);
    await page.click(`button[data-action="open-delete"][data-name="${symName}"]`);
    await sleep(400);
    await expectText('Modal de exclusão de symlink avisa que apenas o atalho será removido',
        'Apenas o atalho será excluído; os dados originais no destino serão preservados.');
    await snap('Upload: exclusão de link simbólico preservando o alvo');
    await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
        page.click('form[action*="/upload/delete"] button[type="submit"]')]);
    check('Exclusão de symlink remove apenas o atalho e preserva o arquivo original no disco',
        !dfs.lstatExistsSync(symPath) && dfs.existsSync(symTarget));
    dfs.rmSync(symTarget);

    // (5) Consumo real no script: SSS_UPLOAD_DIRS e SSS_UPLOAD_CARGA_FISCAL_DIR via sss_context.env
    await login('admin');
    const sid = await diagScript('diag_upload_dirs', path.join(DIAG, 'upload_dirs.sh'),
        'Diagnostico Fase 2: valida SSS_UPLOAD_DIRS e SSS_UPLOAD_<CODE>_DIR via sss_context.env');
    const tid = await runDirect(sid, 'GFPREPROD', {});
    state.tickets.ct33 = tid;
    saveState();
    const fim = await waitStatus(tid, ['Deu certo', 'Deu erro'], 120);
    await sleep(3000);
    await go(`/tickets/detail/${tid}`);
    check(`Ticket #${tid} (diag_upload_dirs) deu certo`, fim.includes('Deu certo'));
    await expectText('Log do script exibe SSS_UPLOAD_DIRS e SSS_UPLOAD_CARGA_FISCAL_DIR com a subpasta criada',
        'Diretorios de Upload ativos:', 'CARGA_FISCAL', '[CARGA_FISCAL] SSS_UPLOAD_CARGA_FISCAL_DIR=',
        'var/shared/carga_fiscal', folder);
    await snap('Log do ticket lendo SSS_UPLOAD_DIRS e SSS_UPLOAD_CARGA_FISCAL_DIR', { full: true });

    // (6) Exclusao do arquivo e da subpasta pela tela (com modal)
    await login(USR_RESTRITO);
    await go(`/upload/index?dir_id=${dirId}&subpath=${encodeURIComponent(folder)}`);
    await page.click(`button[data-action="open-delete"][data-name="${name}"]`);
    await sleep(400);
    await expectText('Modal Confirmar exclusão aberto para o arquivo', 'Confirmar exclusão', name);
    await snap('Upload: confirmação modal de exclusão');
    await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
        page.click('form[action*="/upload/delete"] button[type="submit"]')]);
    check('Arquivo excluído do disco pela tela', !dfs.existsSync(diskFile));
    await go(`/upload/index?dir_id=${dirId}`);
    await page.click(`button[data-action="open-delete"][data-name="${folder}"]`);
    await sleep(400);
    await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
        page.click('form[action*="/upload/delete"] button[type="submit"]')]);
    check('Subpasta excluída do disco pela tela', !dfs.existsSync(path.join(dirDisk, folder)));

    // (7) Camada 1 RBAC: consulta sem UPLOAD_ACCESS recebe 403
    await login('consulta');
    check('consulta sem UPLOAD_ACCESS: 403 em /upload/index', (await go('/upload/index')) === 403);

    // (8) Auditoria completa (UPLOAD_MKDIR, UPLOAD_FILE, UPLOAD_DOWNLOAD, UPLOAD_DELETE)
    await login('admin');
    for (const [act, lbl] of [
        ['UPLOAD_MKDIR', 'Criação de pasta (Upload)'],
        ['UPLOAD_FILE', 'Envio de arquivo (Upload)'],
        ['UPLOAD_DOWNLOAD', 'Download (Upload)'],
        ['UPLOAD_DELETE', 'Exclusão (Upload)'],
    ]) {
        await go(`/audit/index?action=${act}`);
        await expectText(`Auditoria registra ${act} (${lbl})`, lbl, 'CARGA_FISCAL');
    }
    await go('/audit/index?action=UPLOAD_FILE');
    await page.$$eval('td.sss-audit-detail details', (ds) => ds.forEach((d) => { d.open = true; }));
    await snap('Auditoria dos envios do módulo Upload', { full: true });
    check('Script de diagnóstico desativado ao final', await deactivateScript(sid));
    fs.unlinkSync(local);
    note('O módulo Upload opera 100% em disco (zero BLOB no banco, sem vínculo por script), com controle em 2 camadas (RBAC UPLOAD_ACCESS + flags ALLOW_*), gravação atômica (.sss_upload_tmp.<uuid> + os.replace) até upload_max_size_mb (15 GB) e injeção automática de SSS_UPLOAD_DIRS / SSS_UPLOAD_<CODE>_DIR em sss_context.env.');
};

// Modulo Arquivos de Scripts (MANAGE_SCRIPT_FILES: 100% em disco, .bkp/, Decisoes 1A, 2A e 3A).
CTS['CT-34'] = async () => {
    begin('CT-34', 'Arquivos de Scripts (MANAGE_SCRIPT_FILES) — disco compartilhado, .bkp/, vínculos e Decisões 1A/2A/3A');
    const folder = `homolog_sf_${STAMP.toLowerCase()}_${RUN}`;
    const subDisk = path.posix.join(SCRIPT_BASE, folder);
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'sss_ct34_'));
    const fileA = path.join(tmpDir, 'rotina_a.py');
    const fileB = path.join(tmpDir, 'auxiliar.sh');
    const fileSkip = path.join(tmpDir, 'nao_gravar.py');
    const fileSym = path.join(tmpDir, 'atalho_sf.py');
    fs.writeFileSync(fileA, '#!/usr/bin/env python3\nprint("v1_homolog")\n');
    fs.writeFileSync(fileB, '#!/bin/sh\necho ok\n');
    fs.writeFileSync(fileSkip, 'print("nao_deve_gravar")\n');
    fs.writeFileSync(fileSym, 'print("sobrescrita_symlink")\n');

    try {
        // (1) Acesso, item no menu Administracao e atalhos em Scripts
        await login('admin');
        await go('/default/index');
        await expectTextCI('Item Arquivos de Scripts no menu Administração (MANAGE_SCRIPT_FILES)', 'Arquivos de Scripts');
        await go('/admin_scripts/index');
        await expectText('Atalho Arquivos de Scripts no topo de Gestão de Scripts', 'Arquivos de Scripts');
        await go('/admin_scripts/form');
        await expectText('Botão Procurar / Enviar arquivo ao lado de path_file', 'Procurar / Enviar arquivo');

        await go('/script_files/index');
        await expectText('Explorer Arquivos de Scripts exibe raiz scripts_ambiente e vínculos ativos',
            'Arquivos de Scripts', 'scripts_ambiente', 'Nova Pasta', 'Baixar pasta (.zip)',
            'Enviar arquivo(s)', 'utilitarios/', 'Ativos:');
        await snap('Arquivos de Scripts: visão inicial (raiz scripts_ambiente)', { full: true });

        // (2) Nova Pasta, Breadcrumb e Subir um nível
        if (!dfs.existsSync(subDisk)) {
            await page.click('[data-action="open-mkdir"]');
            await sleep(400);
            await expectText('Modal Criar nova pasta aberto em Arquivos de Scripts', 'Criar nova pasta');
            await fill('#sf-mkdir-name', folder);
            await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
                page.click('form[action*="/script_files/mkdir"] button[type="submit"]')]);
            await expectText('Subpasta criada em scripts_ambiente/', `Pasta '${folder}' criada com sucesso.`);
        }
        await go('/script_files/index');
        await clickText('table a', folder + '/', { navigate: true });
        await expectText('Dentro da subpasta: Breadcrumb e Subir um nível', folder, 'Subir um nível');
        check('Subpasta gravada no disco com permissão 0750',
            dfs.existsSync(subDisk) && (dfs.statSync(subDisk).mode & 0o777) === 0o750, subDisk);

        // Helper de envio múltiplo
        const sendBatch = async (paths, replace) => {
            const input = await page.$('#script-files-input');
            await input.uploadFile(...paths);
            await page.$eval('#script-files-replace', (e, v) => { e.checked = v; }, replace);
            if (!replace) {
                await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
                    page.click('form[action*="/script_files/send"] button[type="submit"]')]);
                return;
            }
            await page.click('form[action*="/script_files/send"] button[type="submit"]');
            await sleep(400);
            await expectText('Modal Confirmar sobrescrita com backup (.bkp/) exibido',
                'Confirmar sobrescrita com backup (.bkp/)');
            await snap('Arquivos de Scripts: confirmação modal de backup .bkp/');
            await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
                page.click('[data-action="confirm-replace"]')]);
        };

        // (3) Upload múltiplo atômico + filtros + visualização + Decisão 2A
        await sendBatch([fileA, fileB], false);
        await expectText('Upload múltiplo concluído com sucesso', '2 arquivo(s) enviado(s) com sucesso');
        const diskA = path.posix.join(subDisk, 'rotina_a.py');
        const diskB = path.posix.join(subDisk, 'auxiliar.sh');
        check('Arquivos gravados atomicamente com modo mínimo 0750 e sem .sss_upload_tmp.*',
            dfs.existsSync(diskA) && dfs.existsSync(diskB) &&
            (dfs.statSync(diskA).mode & 0o777) === 0o750 &&
            dfs.readFileSync(diskA, 'utf8').includes('v1_homolog') &&
            dfs.readdirSync(subDisk).every((n) => !n.startsWith('.sss_upload_tmp.')));
        await expectText('Arquivos não vinculados mostram badge e atalho Cadastrar como Script',
            'Não cadastrado', 'Cadastrar como Script');
        await snap('Arquivos de Scripts: após upload múltiplo na subpasta', { full: true });

        // Filtro instantâneo
        await fill('#script-files-search', 'rotina_a');
        await sleep(250);
        const hiddenB = await page.$eval('tr[data-name="auxiliar.sh"]', (r) => r.hidden);
        check('Filtro instantâneo oculta linhas fora do termo buscado', hiddenB === true);
        await fill('#script-files-search', '');
        await sleep(200);

        // Visualizar somente leitura (até 512 KiB)
        await page.click('button[data-action="open-view"][data-name="rotina_a.py"]');
        await page.waitForFunction(() => {
            var el = document.querySelector('[data-ref="viewCode"]');
            return !!el && !el.hidden && (el.textContent || '').includes('v1_homolog');
        }, { timeout: 15000 });
        await expectText('Modal Visualizar exibe conteúdo somente leitura de rotina_a.py', 'v1_homolog');
        await snap('Arquivos de Scripts: modal de visualização somente texto');
        await page.click('[data-action="close-view"]');
        await sleep(250);

        // Decisão 2A: lote com conflito aborta tudo-ou-nada sem gravar nao_gravar.py
        await sendBatch([fileA, fileSkip], false);
        await expectText('Decisão 2A: conflito em lote bloqueia gravação parcial listando arquivo',
            'já existem nesta pasta e nada foi gravado', 'rotina_a.py');
        check('Decisão 2A: arquivo novo do mesmo lote (nao_gravar.py) não foi gravado no disco',
            !dfs.existsSync(path.posix.join(subDisk, 'nao_gravar.py')));

        // (4) Sobrescrita confirmada (.bkp/), download individual/.zip e restauração
        fs.writeFileSync(fileA, '#!/usr/bin/env python3\nprint("v2_homolog")\n');
        await sendBatch([fileA], true);
        await expectText('Sobrescrita confirmada cria backup em .bkp/', 'substituído', '.bkp/');
        await expectText('Botão Versões (1) exibido para o arquivo com backup', 'Versões (1)');
        check('Conteúdo v2_homolog atualizado e backup em .bkp/ presente no disco',
            dfs.readFileSync(diskA, 'utf8').includes('v2_homolog') &&
            dfs.existsSync(path.posix.join(subDisk, '.bkp')));

        const dlA = await fetchInfo(`/script_files/download?subpath=${encodeURIComponent(folder)}&name=rotina_a.py`);
        check('Download individual entrega versão atual (200, nosniff)',
            dlA.status === 200 && dlA.nosniff === 'nosniff' && dlA.text.includes('v2_homolog'),
            `${dlA.status} ${dlA.len} bytes`);
        const dlZip = await fetchInfo(`/script_files/download_zip?subpath=${encodeURIComponent(folder)}`);
        check('Download .zip da subpasta (200, application/zip, começa com PK)',
            dlZip.status === 200 && dlZip.ct === 'application/zip' && dlZip.head[0] === 0x50 && dlZip.head[1] === 0x4b,
            `${dlZip.status} ${dlZip.len} bytes`);

        await page.click('button[data-action="open-backups"][data-name="rotina_a.py"]');
        await page.waitForFunction(() => document.querySelectorAll('[data-ref="backupsBody"] tr').length >= 1,
            { timeout: 15000 });
        await expectText('Modal Versões em .bkp/ lista backup anterior', 'rotina_a.py.', 'Restaurar');
        await snap('Arquivos de Scripts: modal de versões (.bkp/) com histórico');
        const bkpHref = await page.$eval('[data-ref="backupsBody"] a[data-part="download"]', (a) => a.getAttribute('href'));
        const basePath = new URL(BASE_URL).pathname.replace(/\/$/, '');
        const bkpPath = bkpHref.startsWith(BASE_URL)
            ? bkpHref.slice(BASE_URL.length)
            : (bkpHref.startsWith(basePath) ? bkpHref.slice(basePath.length) : bkpHref);
        const bkpDl = await fetchInfo(bkpPath);
        check('Download da versão em .bkp/ devolve v1_homolog (200)',
            bkpDl.status === 200 && bkpDl.text.includes('v1_homolog'), `${bkpDl.status} ${bkpDl.len} bytes`);

        await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
            page.click('[data-ref="backupsBody"] form[action*="/script_files/restore"] button[type="submit"]')]);
        await expectText('Restauração de backup concluída preservando versão anterior em .bkp/',
            'restaurado a partir de', '.bkp/');
        check('Disco restaurado para v1_homolog e Versões (2) exibido',
            dfs.readFileSync(diskA, 'utf8').includes('v1_homolog') && (await has('Versões (2)')));

        // (5) Atalho Cadastrar como Script, bloqueio contra script ativo e Decisão 1A
        const regLink = await page.$('a[href*="/admin_scripts/form"][href*="rotina_a.py"]');
        check('Link Cadastrar como Script presente para rotina_a.py', !!regLink);
        await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }), regLink.click()]);
        const prePath = await page.$eval('#field-path_file', (e) => e.value);
        const preInt = await page.$eval('#field-interpreter', (e) => e.value);
        check('Formulário pré-preenchido com path_file relativo e interpretador sugerido (python3)',
            prePath === `${folder}/rotina_a.py` && preInt === 'python3', `${prePath} | ${preInt}`);
        await snap('Gestão de Scripts: pré-preenchido via Cadastrar como Script');

        const diagName = `diag_sf_${STAMP.toLowerCase()}_${RUN}`;
        await fill('#field-name', diagName);
        await fill('#field-description', 'Diagnostico CT-34 Arquivos de Scripts');
        await fill('#field-param_type', 'NONE');
        await fillScriptCatalog();
        await submit('/admin_scripts/save');
        await expectText('Script cadastrado a partir de Arquivos de Scripts', 'Script salvo com sucesso.');
        const sidMatch = page.url().match(/\/admin_scripts\/form\/(\d+)/);
        const sid = sidMatch ? parseInt(sidMatch[1], 10) : null;
        check('ID do script cadastrado obtido', !!sid, sid ? '#' + sid : 'ausente');

        await go(`/script_files/index?subpath=${encodeURIComponent(folder)}`);
        const exDisabledFile = await page.$eval('tr[data-name="rotina_a.py"] button[disabled]',
            (b) => b.innerText.trim() === 'Excluir').catch(() => false);
        check('Badge Ativo exibido e Excluir bloqueado para arquivo com script ativo',
            (await has(`Ativo: ${diagName}`)) && exDisabledFile);
        await snap('Arquivos de Scripts: vínculo ativo e botão Excluir bloqueado', { full: true });

        await go('/script_files/index');
        const exDisabledDir = await page.$eval(`tr[data-name="${folder}"] button[disabled]`,
            (b) => b.innerText.trim() === 'Excluir').catch(() => false);
        check('Pasta com script ativo também fica bloqueada para exclusão',
            (await has(`Ativos: ${diagName}`)) && exDisabledDir);

        // Desativa script -> permite excluir arquivo (com aviso de script inativo) -> Decisao 1A na reativacao
        check(`Script ${diagName} desativado`, await deactivateScript(sid));
        await go(`/script_files/index?subpath=${encodeURIComponent(folder)}`);
        await expectText('Badge Inativo exibido após desativar script', `Inativo: ${diagName}`);
        await page.click('tr[data-name="rotina_a.py"] button[data-action="open-delete"]');
        await sleep(400);
        await expectText('Modal de exclusão exibe aviso de script inativo vinculado',
            'script(s) inativo(s)', diagName);
        await snap('Arquivos de Scripts: modal de exclusão com aviso de script inativo');
        await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
            page.click('form[action*="/script_files/delete"] button[type="submit"]')]);
        await expectText('Arquivo excluído após desativar script', 'excluído(a) com sucesso');
        check('Arquivo rotina_a.py removido do disco', !dfs.existsSync(diskA));

        await go(`/admin_scripts/form/${sid}`);
        await clickText('button', 'Reativar');
        await confirmModal();
        await expectText('Decisão 1A: reativação bloqueada com arquivo ausente em scripts_ambiente/',
            'Não foi possível reativar');
        await snap('Gestão de Scripts: bloqueio de reativação com arquivo ausente (Decisão 1A)');

        // (6) Symlink (Decisão 3A) e exclusão preservando alvo real + limpeza da subpasta
        const symTarget = path.posix.join('/tmp', `sss_homolog_sym_${STAMP.toLowerCase()}.py`);
        const symPath = path.posix.join(subDisk, 'atalho_sf.py');
        dfs.writeFileSync(symTarget, 'print("alvo-symlink-preservado")\n');
        dfs.symlinkSync(symTarget, symPath);
        await go(`/script_files/index?subpath=${encodeURIComponent(folder)}`);
        await expectText('Link simbólico exibido com badge Link simbólico', 'atalho_sf.py', 'Link simbólico');

        await sendBatch([fileSym], true);
        await expectText('Decisão 3A: recusa sobrescrever link simbólico mesmo com confirmação',
            'link simbólico', 'atalho_sf.py');
        check('Decisão 3A: link simbólico e destino real intactos',
            dfs.lstatExistsSync(symPath) && dfs.readFileSync(symTarget, 'utf8').includes('alvo-symlink-preservado'));

        await page.click('tr[data-name="atalho_sf.py"] button[data-action="open-delete"]');
        await sleep(400);
        await expectText('Modal de exclusão de symlink avisa preservação do destino real',
            'Apenas o atalho será excluído; o destino real no servidor será preservado.');
        await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
            page.click('form[action*="/script_files/delete"] button[type="submit"]')]);
        check('Symlink removido via os.unlink preservando destino real no disco',
            !dfs.lstatExistsSync(symPath) && dfs.existsSync(symTarget));
        dfs.rmSync(symTarget);

        // Exclui subpasta temporária da rodada (scripts_ambiente fica limpo)
        await go('/script_files/index');
        await page.click(`tr[data-name="${folder}"] button[data-action="open-delete"]`);
        await sleep(400);
        await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
            page.click('form[action*="/script_files/delete"] button[type="submit"]')]);
        check('Subpasta de homologação excluída com sucesso (scripts_ambiente limpo)', !dfs.existsSync(subDisk));

        // (7) RBAC 403 para não-admin e Auditoria SCRIPT_FILE_*
        for (const usr of ['op.prod', USR_RESTRITO, 'consulta']) {
            await login(usr);
            check(`${usr} sem MANAGE_SCRIPT_FILES recebe 403 em /script_files/index`,
                (await go('/script_files/index')) === 403);
        }

        await login('admin');
        for (const [act, lbl] of [
            ['SCRIPT_FILE_MKDIR', 'Criação de pasta de scripts'],
            ['SCRIPT_FILE_UPLOAD', 'Envio de arquivo de script'],
            ['SCRIPT_FILE_DOWNLOAD', 'Download de arquivo de script'],
            ['SCRIPT_FILE_RESTORE', 'Restauração de backup de script'],
            ['SCRIPT_FILE_DELETE', 'Exclusão de arquivo de script'],
        ]) {
            await go(`/audit/index?action=${act}`);
            await expectText(`Auditoria registra ${act} (${lbl}) em Arquivos de Scripts`,
                lbl, 'Arquivos de Scripts');
        }
        await go('/audit/index?action=SCRIPT_FILE_UPLOAD');
        await page.$$eval('td.sss-audit-detail details', (ds) => ds.forEach((d) => { d.open = true; }));
        await snap('Auditoria das operações em Arquivos de Scripts (SHA-256 e .bkp/)', { full: true });
    } finally {
        fs.rmSync(tmpDir, { recursive: true, force: true });
    }
    note('O módulo Arquivos de Scripts (MANAGE_SCRIPT_FILES) opera 100% em disco sobre scripts_ambiente/ (14ª funcionalidade RBAC, zero tabelas novas), garantindo upload múltiplo atômico tudo-ou-nada (Decisão 2A), backups automáticos e restauração em .bkp/, proteção de symlinks (Decisão 3A), bloqueio de exclusão contra scripts ativos e validação física na reativação (Decisão 1A).');
};

// Parâmetros Compartilhados (tbsss_param_records): RBAC, validação, CRUD Web e sincronização pelo agente.
CTS['CT-35'] = async () => {
    begin('CT-35', 'Parâmetros Compartilhados: RBAC, validação, CRUD, params.csv e SSS_PARAMS_CSV');
    const appPath = new URL(BASE_URL).pathname.replace(/\/$/, '');
    const profileId = await idFromList('/admin_profiles/index?name=CONSULTA', 'CONSULTA', '/admin_profiles/form/');
    check('Perfil CONSULTA encontrado para o teste de leitura', !!profileId, profileId ? '#' + profileId : 'ausente');
    if (!profileId) return;

    const groupCode = `${STAMP}_PARAMS_CSV_${RUN}`;
    const savedState = state.paramsCsv && state.paramsCsv.groupCode === groupCode
        ? state.paramsCsv
        : null;
    const originalFunctions = savedState
        ? savedState.originalFunctions
        : await matrixChecked(profileId, 'funcs');
    state.paramsCsv = { groupCode, profileId, originalFunctions };
    saveState();

    const agentName = agentOf('GFPREPROD');
    const agentVar = path.join(APP, 'var', agentName);
    const paramsCsvPath = path.join(agentVar, 'params.csv');
    const backupDir = path.join(agentVar, '.bkp');
    // CR-040: params_sync_interval_seconds e params_max_backups ficam na tela Configurações; a rodada usa o padrão
    // do sistema (SSS_PARAMS_SYNC_S e SSS_PARAMS_MAX_BACKUPS informam outro valor cadastrado).
    const syncIntervalS = Math.max(1, parseInt(process.env.SSS_PARAMS_SYNC_S || '30', 10) || 30);
    const syncTimeoutMs = (syncIntervalS + 20) * 1000;
    const maxBackups = Math.max(1, parseInt(process.env.SSS_PARAMS_MAX_BACKUPS || '100', 10) || 100);
    const csvHeader = 'group_code|sort_order|val_01|val_02|val_03|val_04|val_05|val_06|val_07|val_08|val_09|val_10';

    const backupNames = () => dfs.existsSync(backupDir)
        ? dfs.readdirSync(backupDir).filter((name) => /^params_\d{8}_\d{6}_\d+(?:_\d+)?\.csv$/.test(name))
        : [];
    const waitForCsv = async (predicate, timeoutMs = syncTimeoutMs) => {
        const deadline = Date.now() + timeoutMs;
        let content = '';
        while (Date.now() < deadline) {
            if (dfs.existsSync(paramsCsvPath)) {
                content = dfs.readFileSync(paramsCsvPath, 'utf8');
                if (predicate(content)) return { ok: true, content };
            }
            await sleep(2000);
        }
        return { ok: false, content };
    };
    const submitRawParamForm = async (values) => page.evaluate(async (prefix, fields) => {
        const csrf = document.querySelector('input[name="_csrf"]');
        if (!csrf) return { status: 0, text: 'token CSRF ausente' };
        const body = new URLSearchParams(fields);
        body.set('_csrf', csrf.value);
        const response = await fetch(prefix + '/admin_param_records/save', {
            method: 'POST', credentials: 'same-origin',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded', 'X-CSRF-Token': csrf.value },
            body: body.toString(),
        });
        return { status: response.status, text: await response.text() };
    }, appPath, values);
    const deleteTestRows = async () => {
        let id = await idFromList(`/admin_param_records/index?group_code=${encodeURIComponent(groupCode)}`,
            groupCode, '/admin_param_records/form/');
        while (id) {
            await go(`/admin_param_records/index?group_code=${encodeURIComponent(groupCode)}`);
            const opened = await clickText('table tbody button', 'Excluir');
            if (!opened || !(await confirmModal())) return false;
            id = await idFromList(`/admin_param_records/index?group_code=${encodeURIComponent(groupCode)}`,
                groupCode, '/admin_param_records/form/');
        }
        return true;
    };

    let cleanupComplete = false;
    try {
        // Give CONSULTA only the CSV read feature; its original feature set is restored in finally.
        await login('admin');
        const existing = await idFromList(`/admin_param_records/index?group_code=${encodeURIComponent(groupCode)}`,
            groupCode, '/admin_param_records/form/');
        if (existing) await deleteTestRows();
        await setMatrix(profileId, { funcs: ['VIEW_PARAM_RECORDS'] });
        check('CONSULTA temporariamente possui somente VIEW_PARAM_RECORDS',
            sameSet(await matrixChecked(profileId, 'funcs'), ['VIEW_PARAM_RECORDS']));

        await login('consulta');
        const listStatus = await go(`/admin_param_records/index?group_code=${encodeURIComponent(groupCode)}`);
        check('VIEW_PARAM_RECORDS permite consultar a lista e aplicar filtros',
            listStatus === 200 && await has('Parâmetros Compartilhados'));
        await expectNoText('Perfil somente leitura não vê ações de escrita',
            'Novo parâmetro', 'Editar', 'Desativar', 'Reativar', 'Excluir');
        await snap('Parâmetros Compartilhados: perfil somente leitura com VIEW_PARAM_RECORDS', { full: true });

        const deniedPost = await page.evaluate(async (prefix, fields) => {
            const csrf = document.querySelector('input[name="_csrf"]');
            if (!csrf) return { status: 0, text: 'token CSRF ausente' };
            const body = new URLSearchParams(fields);
            body.set('_csrf', csrf.value);
            const response = await fetch(prefix + '/admin_param_records/save', {
                method: 'POST', credentials: 'same-origin',
                headers: { 'Content-Type': 'application/x-www-form-urlencoded', 'X-CSRF-Token': csrf.value },
                body: body.toString(),
            });
            return { status: response.status, text: await response.text() };
        }, appPath, { group_code: `${groupCode}_DENIED`, sort_order: '10', active: 'Y' });
        check('POST de escrita com CSRF válido é negado sem MANAGE_PARAM_RECORDS',
            deniedPost.status === 403 && deniedPost.text.includes('Você não tem permissão'),
            'HTTP ' + deniedPost.status);
        const formDenied = await go('/admin_param_records/form');
        check('Acesso direto ao formulário de escrita retorna 403', formDenied === 403, 'HTTP ' + formDenied);

        await login('admin');
        await go('/admin_param_records/form');
        const invalidValues = {
            group_code: `${groupCode}|PIPE`, sort_order: '10', active: 'Y', description: 'linha 1\r\nlinha 2',
            val_01: 'carriage\rreturn', val_02: 'line\nbreak', val_03: 'controle\u0001interno',
        };
        const invalidResult = await submitRawParamForm(invalidValues);
        const forbiddenCount = (invalidResult.text.match(/Não são permitidos o caractere/g) || []).length;
        check('Pipe, CR, LF e controle são recusados sem truncamento',
            invalidResult.status === 200 && forbiddenCount >= 5,
            `HTTP ${invalidResult.status}; ${forbiddenCount} erro(s) de campo`);

        const oversizedResult = await submitRawParamForm({
            group_code: 'G'.repeat(501), sort_order: '10', active: 'Y', val_01: 'V'.repeat(501),
        });
        check('group_code e val_01 acima de 500 caracteres são recusados',
            oversizedResult.status === 200 &&
            oversizedResult.text.includes('O código do grupo deve ter no máximo 500 caracteres.') &&
            oversizedResult.text.includes('O valor deve ter no máximo 500 caracteres.'),
            'HTTP ' + oversizedResult.status);

        const beforeCsv = await waitForCsv((content) => content.startsWith(csvHeader + '\n'));
        check('params.csv inicial presente com cabeçalho delimitado por |', beforeCsv.ok,
            beforeCsv.ok ? paramsCsvPath : 'arquivo ausente após sincronização');
        if (!beforeCsv.ok) return;

        await go('/admin_param_records/form');
        await fill('#field-group_code', groupCode);
        await fill('#field-sort_order', '10');
        await fill('#field-active', 'Y');
        await fill('#field-description', 'Registro temporário da homologação CT-35');
        await fill('#field-val_01', 'CT35_VALUE_V1');
        await snap('Parâmetros Compartilhados: inclusão do registro temporário', { full: true });
        await submit('/admin_param_records/save');
        await expectText('Registro CSV criado pela interface', 'Registro de parâmetro compartilhado salvo com sucesso.');
        let recordId = await idFromList(`/admin_param_records/index?group_code=${encodeURIComponent(groupCode)}`,
            groupCode, '/admin_param_records/form/');
        check('ID do registro temporário obtido pela lista', !!recordId, recordId ? '#' + recordId : 'ausente');
        if (!recordId) return;
        state.paramsCsv.recordId = recordId;
        saveState();
        await snap('Parâmetros Compartilhados: registro gerenciado pelo administrador', { full: true });

        let csvState = await waitForCsv((content) => content.includes(`${groupCode}|10|CT35_VALUE_V1`));
        check('Agente exporta o registro ativo para params.csv', csvState.ok);
        check('params.csv permanece em modo 0600',
            dfs.existsSync(paramsCsvPath) && (dfs.statSync(paramsCsvPath).mode & 0o777) === 0o600);
        if (!csvState.ok) return;

        const backupsBeforeEdit = backupNames();
        await go(`/admin_param_records/form/${recordId}`);
        await fill('#field-val_01', 'CT35_VALUE_V2');
        await submit('/admin_param_records/save');
        await expectText('Edição do valor CSV salva pela interface', 'Registro de parâmetro compartilhado salvo com sucesso.');
        csvState = await waitForCsv((content) => content.includes(`${groupCode}|10|CT35_VALUE_V2`));
        const backupsAfterEdit = backupNames();
        const newBackups = backupsAfterEdit.filter((name) => !backupsBeforeEdit.includes(name));
        check('Alteração real atualiza params.csv e cria backup anterior em .bkp/',
            csvState.ok && newBackups.length > 0,
            `${newBackups.length} backup(s) novo(s); total=${backupsAfterEdit.length}`);
        if (newBackups.length) {
            const newestBackup = newBackups.sort().slice(-1)[0];
            check('Backup params_*.csv tem modo 0600',
                (dfs.statSync(path.join(backupDir, newestBackup)).mode & 0o777) === 0o600,
                newestBackup);
        }
        check('Retenção params_max_backups respeitada', backupsAfterEdit.length <= maxBackups,
            `${backupsAfterEdit.length}/${maxBackups}`);

        await sleep((syncIntervalS + 5) * 1000);
        check('Sincronização sem alteração real não cria novo backup', backupNames().length === backupsAfterEdit.length);

        await go(`/admin_param_records/index?group_code=${encodeURIComponent(groupCode)}`);
        check('Ação Desativar disponível para MANAGE_PARAM_RECORDS',
            await clickText('table tbody button', 'Desativar'));
        await confirmModal();
        await expectText('Registro temporário desativado na interface', 'Registro desativado');
        csvState = await waitForCsv((content) => !content.includes(`${groupCode}|`));
        check('Registro inativo removido de params.csv na sincronização', csvState.ok);

        await go(`/admin_param_records/index?group_code=${encodeURIComponent(groupCode)}`);
        check('Ação Reativar disponível para MANAGE_PARAM_RECORDS',
            await clickText('table tbody button', 'Reativar'));
        await confirmModal();
        csvState = await waitForCsv((content) => content.includes(`${groupCode}|10|CT35_VALUE_V2`));
        check('Registro reativado volta a params.csv', csvState.ok);

        const countFile = path.posix.join(SCRIPT_BASE, 'utilitarios', 'contar_linhas_arquivo.sh');
        const ticketId = await createTicket('contar_linhas_arquivo', 'GFPREPROD', { caminho_arquivo: countFile });
        check('Ticket para validar SSS_PARAMS_CSV criado', !!ticketId, ticketId ? '#' + ticketId : 'ausente');
        if (ticketId) {
            const finalStatus = await waitStatus(ticketId, ['Deu certo', 'Deu erro'], 120);
            check('Ticket terminou após consumir o contexto', finalStatus === 'Deu certo', finalStatus);
            const ticketAgent = agentOf('GFPREPROD');
            const contextPath = path.join(APP, 'var', ticketAgent, 'works', `ticket_${ticketId}`, 'sss_context.env');
            const context = dfs.existsSync(contextPath) ? dfs.readFileSync(contextPath, 'utf8') : '';
            check('sss_context.env expõe SSS_PARAMS_CSV com o caminho params.csv',
                context.includes('SSS_PARAMS_CSV=') && context.includes(paramsCsvPath), contextPath);
            await snap('Ticket com SSS_PARAMS_CSV no sss_context.env', { full: true });
        }

        const adminCfgMax = process.env.SSS_PARAMS_MAX_BACKUPS || 'padrão 100';
        note(`Parâmetros Compartilhados sincronizados pelo agente ${agentOf('GFPREPROD')}; params_max_backups=${adminCfgMax}.`);
    } finally {
        try {
            await login('admin');
            const removed = await deleteTestRows();
            check('Registro temporário do CT-35 removido pela interface', removed);
            const cleanCsv = await waitForCsv((content) => !content.includes(`${groupCode}|`));
            check('params.csv não mantém a linha temporária após limpeza', cleanCsv.ok);
            await setMatrix(profileId, { funcs: originalFunctions });
            const restored = sameSet(await matrixChecked(profileId, 'funcs'), originalFunctions);
            check('Matriz original do perfil CONSULTA restaurada', restored);
            cleanupComplete = removed && cleanCsv.ok && restored;
        } catch (error) {
            check('Limpeza do CT-35 concluiu sem erro', false,
                error && error.stack ? error.stack.split('\n').slice(0, 3).join(' ') : error);
        }
        if (cleanupComplete) {
            delete state.paramsCsv;
        }
        saveState();
    }
};

// CT-36 (Etapa 2): Agentes por Ambiente. O vinculo agente <-> ambiente e editado pela tela e o agente o
// rele a cada ciclo (orchestrator_interval_s = 10), sem reiniciar. O caso inclui o agente do GFPREPROD no
// CLONE6, confere a lista publicada no painel Agentes e devolve o vinculo do seed (sempre, no finally).
async function agentPanelInfo(code) {
    await go('/audit/agents');
    return page.evaluate((c) => {
        const art = document.querySelector(`article[aria-labelledby="agent-${c}"]`);
        if (!art) return null;
        const info = {};
        for (const dt of art.querySelectorAll('dl.sss-summary dt')) {
            const dd = dt.nextElementSibling;
            info[dt.innerText.trim()] = dd ? dd.innerText.trim() : '';
        }
        return info;
    }, code);
}

async function waitAgentEnvironments(code, predicate, timeoutS) {
    const until = Date.now() + timeoutS * 1000;
    let info = null;
    while (Date.now() < until) {
        info = await agentPanelInfo(code);
        if (info && predicate((info['Ambientes'] || '').split(',').map((x) => x.trim()).filter(Boolean))) return info;
        await sleep(3000);
    }
    return info;
}

async function agentEnvsRow(envName) {
    await go(`/admin_agent_envs/index?name=${envName}`);
    return page.$$eval('table tbody tr', (trs, n) => {
        for (const tr of trs) {
            const cells = Array.from(tr.querySelectorAll('td')).map((td) => td.innerText.trim());
            if (cells[0] === n) return cells[1] || '';
        }
        return null;
    }, envName);
}

async function saveAgentEnvs(envId, keep, extra) {
    await go(`/admin_agent_envs/form/${envId}`);
    await page.$$eval('input[name="agents"]', (boxes, k) => {
        for (const b of boxes) b.checked = k.includes(b.value);
    }, keep);
    await fill('#field-new_agents', extra || '');
    await submit('/admin_agent_envs/save');
}

CTS['CT-36'] = async () => {
    begin('CT-36', 'Agentes por Ambiente (Etapa 2): vínculo pela tela, relido pelo agente sem reiniciar');
    const ENV = 'CLONE6';
    const extraAgent = agentOf('GFPREPROD');
    const seedAgent = agentOf(ENV);
    await login('admin');
    // (1) Menu, lista e situação dos agentes
    const st = await go('/admin_agent_envs/index');
    check('admin abre Agentes por Ambiente (MANAGE_AGENT_ENVS)', st === 200, 'status ' + st);
    await expectTextCI('Item Agentes por Ambiente no menu Administração', 'Agentes por Ambiente');
    await expectText('Lista com os ambientes e os agentes do seed, com a situação de cada agente',
        'GFPREPROD', ENV, `${extraAgent} (Ativo)`, `${seedAgent} (Ativo)`);
    await snap('Agentes por Ambiente: lista por ambiente', { full: true });
    const envId = await idFromList(`/admin_agent_envs/index?name=${ENV}`, ENV, '/admin_agent_envs/form/');
    check(`Link de edição do ${ENV}`, !!envId, envId);
    if (!envId) return;
    const before = await agentPanelInfo(extraAgent);
    check(`Painel Agentes: ${extraAgent} publica só o vínculo do seed, sem ${ENV}`,
        before && !before['Ambientes'].includes(ENV), before && before['Ambientes']);
    try {
        // (2) Formulário e validação do código
        await go(`/admin_agent_envs/form/${envId}`);
        await expectText(`Formulário do ${ENV} com o agente vinculado marcado`, 'Agentes do ambiente', ENV, seedAgent, 'Incluir agentes');
        check(`${seedAgent} marcado no formulário`, await page.$eval(`input[name="agents"][value="${seedAgent}"]`, (e) => e.checked).catch(() => false));
        await snap(`Agentes do ambiente ${ENV}: formulário`);
        await saveAgentEnvs(envId, [seedAgent], 'Agente X!');
        check('Código fora da regra agente* é recusado no campo', (await errorOf('new_agents')).includes('Código de agente inválido'), await errorOf('new_agents'));
        await snap('Código de agente inválido recusado');
        await saveAgentEnvs(envId, [seedAgent], '');
        await expectText('Salvar sem mudança avisa e não grava', 'Nenhuma alteração: a lista de agentes do ambiente já era esta.');
        // (3) Inclusão: o agente passa a atender o ambiente sem reiniciar
        await saveAgentEnvs(envId, [seedAgent], extraAgent);
        await expectText('Inclusão salva', 'Agentes do ambiente salvos com sucesso.');
        const row = await agentEnvsRow(ENV);
        check(`Lista do ${ENV} com ${seedAgent} e ${extraAgent}`, !!row && row.includes(seedAgent) && row.includes(extraAgent), row);
        const after = await waitAgentEnvironments(extraAgent, (envs) => envs.includes(ENV), 90);
        check(`${extraAgent} relê o vínculo e publica ${ENV} em até 90 s (painel Agentes)`,
            after && after['Ambientes'].split(',').map((x) => x.trim()).includes(ENV), after && after['Ambientes']);
        check(`${extraAgent} não reiniciou (mesmo "Iniciado em")`, before && after && before['Iniciado em'] === after['Iniciado em'],
            `${before && before['Iniciado em']} → ${after && after['Iniciado em']}`);
        await snap(`Painel Agentes: ${extraAgent} com ${ENV} publicado sem reiniciar`, { selector: `article[aria-labelledby="agent-${extraAgent}"]` });
    } finally {
        // (4) Retirada: volta ao vínculo do seed
        await login('admin');
        await saveAgentEnvs(envId, [seedAgent], '');
    }
    await expectText('Retirada salva (vínculo do seed de volta)', 'Agentes do ambiente salvos com sucesso.');
    const back = await waitAgentEnvironments(extraAgent, (envs) => !envs.includes(ENV), 90);
    check(`${extraAgent} deixa de publicar ${ENV} pela releitura`, back && !back['Ambientes'].includes(ENV), back && back['Ambientes']);
    const rowBack = await agentEnvsRow(ENV);
    check(`Lista do ${ENV} de volta só com ${seedAgent}`, rowBack === `${seedAgent} (Ativo)`, rowBack);
    // (5) Auditoria AGENT_ENVS_UPDATE na entidade do ambiente
    await go('/audit/index?action=AGENT_ENVS_UPDATE');
    await expectText('Auditoria registra as duas alterações (Agentes do ambiente)', 'Agentes do ambiente', extraAgent);
    await snap('Auditoria: Agentes do ambiente');
    // (6) RBAC: sem MANAGE_AGENT_ENVS, 403 e sem o item no menu
    for (const user of ['op.prod', 'consulta', USR_RESTRITO]) {
        await login(user);
        const s403 = await go('/admin_agent_envs/index');
        check(`${user} sem MANAGE_AGENT_ENVS: 403`, s403 === 403, 'status ' + s403);
    }
    await login('op.prod');
    await go('/default/index');
    await expectNoTextCI('op.prod sem o item Agentes por Ambiente no menu', 'Agentes por Ambiente');
    note(`O vínculo fica em tbsss_agent_envs; o agente o relê a cada ciclo do orquestrador (10 s). O caso incluiu ${extraAgent} no ${ENV} e o devolveu ao seed (${seedAgent}).`);
};

// CT-37 (H1): seguranca transversal. ROUTE_GUARDS e a tabela de todas as rotas da aplicacao (gerada dos
// controllers: metodo e funcionalidade exigida; QUERY = VIEW_LOGS ou EXEC_SCRIPT; LOGIN = so sessao). O caso
// confere, para cada perfil de teste, o 403 em GET e em POST (com CSRF valido) de toda rota sem a permissao,
// o 405 por metodo errado, a recusa de POST sem token, com token errado, sem Origin e com Origin externo, e os
// cabecalhos de seguranca. Nenhum POST chega a gravar: a guarda recusa antes da acao.
const ROUTE_GUARDS = [
    ['/admin_agent_envs/index', 'GET', ['MANAGE_AGENT_ENVS'], 'FEAT'],
    ['/admin_agent_envs/form', 'GET', ['MANAGE_AGENT_ENVS'], 'FEAT'],
    ['/admin_agent_envs/save', 'POST', ['MANAGE_AGENT_ENVS'], 'FEAT'],
    ['/admin_environments/index', 'GET', ['MANAGE_ENVIRONMENTS'], 'FEAT'],
    ['/admin_environments/form', 'GET', ['MANAGE_ENVIRONMENTS'], 'FEAT'],
    ['/admin_environments/save', 'POST', ['MANAGE_ENVIRONMENTS'], 'FEAT'],
    ['/admin_environments/toggle_active', 'POST', ['MANAGE_ENVIRONMENTS'], 'FEAT'],
    ['/admin_exec_groups/index', 'GET', ['MANAGE_EXEC_GROUPS'], 'FEAT'],
    ['/admin_exec_groups/form', 'GET', ['MANAGE_EXEC_GROUPS'], 'FEAT'],
    ['/admin_exec_groups/save', 'POST', ['MANAGE_EXEC_GROUPS'], 'FEAT'],
    ['/admin_exec_groups/step_form', 'GET', ['MANAGE_EXEC_GROUPS'], 'FEAT'],
    ['/admin_exec_groups/save_step', 'POST', ['MANAGE_EXEC_GROUPS'], 'FEAT'],
    ['/admin_exec_groups/step_up', 'POST', ['MANAGE_EXEC_GROUPS'], 'FEAT'],
    ['/admin_exec_groups/step_down', 'POST', ['MANAGE_EXEC_GROUPS'], 'FEAT'],
    ['/admin_exec_groups/step_remove', 'POST', ['MANAGE_EXEC_GROUPS'], 'FEAT'],
    ['/admin_exec_groups/toggle_active', 'POST', ['MANAGE_EXEC_GROUPS'], 'FEAT'],
    ['/admin_param_records/index', 'GET', ['VIEW_PARAM_RECORDS', 'MANAGE_PARAM_RECORDS'], 'FEAT'],
    ['/admin_param_records/form', 'GET', ['MANAGE_PARAM_RECORDS'], 'FEAT'],
    ['/admin_param_records/save', 'POST', ['MANAGE_PARAM_RECORDS'], 'FEAT'],
    ['/admin_param_records/toggle', 'POST', ['MANAGE_PARAM_RECORDS'], 'FEAT'],
    ['/admin_param_records/delete', 'POST', ['MANAGE_PARAM_RECORDS'], 'FEAT'],
    ['/admin_parameters/index', 'GET', ['MANAGE_PARAMETERS'], 'FEAT'],
    ['/admin_parameters/form', 'GET', ['MANAGE_PARAMETERS'], 'FEAT'],
    ['/admin_parameters/save', 'POST', ['MANAGE_PARAMETERS'], 'FEAT'],
    ['/admin_parameters/toggle_active', 'POST', ['MANAGE_PARAMETERS'], 'FEAT'],
    ['/admin_parameters/test_regex', 'POST', ['MANAGE_PARAMETERS'], 'FEAT'],
    ['/admin_profiles/index', 'GET', ['MANAGE_PROFILES'], 'FEAT'],
    ['/admin_profiles/form', 'GET', ['MANAGE_PROFILES'], 'FEAT'],
    ['/admin_profiles/save', 'POST', ['MANAGE_PROFILES'], 'FEAT'],
    ['/admin_profiles/toggle_active', 'POST', ['MANAGE_PROFILES'], 'FEAT'],
    ['/admin_profiles/who_can', 'GET', ['MANAGE_PROFILES'], 'FEAT'],
    ['/admin_profiles/matrix', 'GET', ['MANAGE_PROFILES'], 'FEAT'],
    ['/admin_profiles/save_matrix', 'POST', ['MANAGE_PROFILES'], 'FEAT'],
    ['/admin_scripts/index', 'GET', ['MANAGE_SCRIPTS'], 'FEAT'],
    ['/admin_scripts/form', 'GET', ['MANAGE_SCRIPTS'], 'FEAT'],
    ['/admin_scripts/save', 'POST', ['MANAGE_SCRIPTS'], 'FEAT'],
    ['/admin_scripts/toggle_active', 'POST', ['MANAGE_SCRIPTS'], 'FEAT'],
    ['/admin_scripts/homologation', 'GET', ['MANAGE_SCRIPTS'], 'FEAT'],
    ['/admin_scripts/save_homologation', 'POST', ['MANAGE_SCRIPTS'], 'FEAT'],
    ['/admin_scripts/parameters', 'GET', ['MANAGE_SCRIPTS'], 'FEAT'],
    ['/admin_scripts/save_parameters', 'POST', ['MANAGE_SCRIPTS'], 'FEAT'],
    ['/admin_scripts/preview', 'POST', ['MANAGE_SCRIPTS'], 'FEAT'],
    ['/admin_settings/index', 'GET', ['MANAGE_SETTINGS'], 'FEAT'],
    ['/admin_settings/form', 'GET', ['MANAGE_SETTINGS'], 'FEAT'],
    ['/admin_settings/save', 'POST', ['MANAGE_SETTINGS'], 'FEAT'],
    ['/admin_settings/reset', 'POST', ['MANAGE_SETTINGS'], 'FEAT'],
    ['/admin_upload_dirs/index', 'GET', ['MANAGE_UPLOAD_DIRS'], 'FEAT'],
    ['/admin_upload_dirs/form', 'GET', ['MANAGE_UPLOAD_DIRS'], 'FEAT'],
    ['/admin_upload_dirs/save', 'POST', ['MANAGE_UPLOAD_DIRS'], 'FEAT'],
    ['/admin_users/index', 'GET', ['MANAGE_USERS'], 'FEAT'],
    ['/admin_users/form', 'GET', ['MANAGE_USERS'], 'FEAT'],
    ['/admin_users/save', 'POST', ['MANAGE_USERS'], 'FEAT'],
    ['/admin_users/toggle_active', 'POST', ['MANAGE_USERS'], 'FEAT'],
    ['/admin_users/reset_password', 'POST', ['MANAGE_USERS'], 'FEAT'],
    ['/admin_users/unlock', 'POST', ['MANAGE_USERS'], 'FEAT'],
    ['/audit/index', 'GET', ['VIEW_AUDIT'], 'FEAT'],
    ['/audit/export', 'POST', ['VIEW_AUDIT'], 'FEAT'],
    ['/audit/agents', 'GET', ['VIEW_AUDIT'], 'FEAT'],
    ['/docs/manual', 'GET', [], 'LOGIN'],
    ['/docs/readme', 'GET', ['VIEW_TECH_DOCS'], 'FEAT'],
    ['/docs/agents', 'GET', ['VIEW_TECH_DOCS'], 'FEAT'],
    ['/docs/image', 'GET', [], 'LOGIN'],
    ['/exec_groups/index', 'GET', ['VIEW_LOGS', 'EXEC_SCRIPT'], 'QUERY'],
    ['/exec_groups/run', 'GET', ['EXEC_SCRIPT'], 'FEAT'],
    ['/exec_groups/view', 'GET', ['VIEW_LOGS', 'EXEC_SCRIPT'], 'QUERY'],
    ['/exec_groups/cancel', 'POST', ['VIEW_LOGS', 'EXEC_SCRIPT'], 'QUERY'],
    ['/exec_groups/resume', 'POST', ['EXEC_SCRIPT'], 'FEAT'],
    ['/inputs/index', 'GET', ['SCRIPT_INPUT_ACCESS'], 'FEAT'],
    ['/inputs/mkdir', 'POST', ['SCRIPT_INPUT_ACCESS'], 'FEAT'],
    ['/inputs/send', 'POST', ['SCRIPT_INPUT_ACCESS'], 'FEAT'],
    ['/inputs/download', 'GET', ['SCRIPT_INPUT_ACCESS'], 'FEAT'],
    ['/inputs/download_zip', 'GET', ['SCRIPT_INPUT_ACCESS'], 'FEAT'],
    ['/inputs/delete', 'POST', ['SCRIPT_INPUT_ACCESS'], 'FEAT'],
    ['/logs/chunk', 'GET', ['VIEW_LOGS', 'EXEC_SCRIPT'], 'QUERY'],
    ['/logs/download', 'GET', ['VIEW_LOGS', 'EXEC_SCRIPT'], 'QUERY'],
    ['/outputs/index', 'GET', ['DOWNLOAD_OUTPUT'], 'FEAT'],
    ['/outputs/files', 'GET', ['DOWNLOAD_OUTPUT'], 'FEAT'],
    ['/outputs/download_zip', 'GET', ['DOWNLOAD_OUTPUT'], 'FEAT'],
    ['/outputs/download_file', 'GET', ['DOWNLOAD_OUTPUT'], 'FEAT'],
    ['/schedules/index', 'GET', ['MANAGE_SCHEDULES'], 'FEAT'],
    ['/schedules/agenda', 'GET', ['MANAGE_SCHEDULES'], 'FEAT'],
    ['/schedules/form', 'GET', ['MANAGE_SCHEDULES'], 'FEAT'],
    ['/schedules/save', 'POST', ['MANAGE_SCHEDULES'], 'FEAT'],
    ['/schedules/pause', 'POST', ['MANAGE_SCHEDULES'], 'FEAT'],
    ['/schedules/resume', 'POST', ['MANAGE_SCHEDULES'], 'FEAT'],
    ['/schedules/preview', 'POST', ['MANAGE_SCHEDULES'], 'FEAT'],
    ['/script_files/index', 'GET', ['MANAGE_SCRIPT_FILES'], 'FEAT'],
    ['/script_files/mkdir', 'POST', ['MANAGE_SCRIPT_FILES'], 'FEAT'],
    ['/script_files/send', 'POST', ['MANAGE_SCRIPT_FILES'], 'FEAT'],
    ['/script_files/view', 'GET', ['MANAGE_SCRIPT_FILES'], 'FEAT'],
    ['/script_files/backups', 'GET', ['MANAGE_SCRIPT_FILES'], 'FEAT'],
    ['/script_files/download', 'GET', ['MANAGE_SCRIPT_FILES'], 'FEAT'],
    ['/script_files/download_backup', 'GET', ['MANAGE_SCRIPT_FILES'], 'FEAT'],
    ['/script_files/download_zip', 'GET', ['MANAGE_SCRIPT_FILES'], 'FEAT'],
    ['/script_files/restore', 'POST', ['MANAGE_SCRIPT_FILES'], 'FEAT'],
    ['/script_files/delete', 'POST', ['MANAGE_SCRIPT_FILES'], 'FEAT'],
    ['/tickets/new', 'GET', ['EXEC_SCRIPT'], 'FEAT'],
    ['/tickets/catalog', 'GET', ['EXEC_SCRIPT'], 'FEAT'],
    ['/tickets/history', 'GET', ['EXEC_SCRIPT'], 'FEAT'],
    ['/tickets/create', 'POST', ['EXEC_SCRIPT'], 'FEAT'],
    ['/tickets/preview', 'POST', ['EXEC_SCRIPT'], 'FEAT'],
    ['/tickets/index', 'GET', ['VIEW_LOGS', 'EXEC_SCRIPT'], 'QUERY'],
    ['/tickets/detail', 'GET', ['VIEW_LOGS', 'EXEC_SCRIPT'], 'QUERY'],
    ['/tickets/output', 'GET', ['VIEW_LOGS', 'EXEC_SCRIPT'], 'QUERY'],
    ['/tickets/output_file', 'GET', ['VIEW_LOGS', 'EXEC_SCRIPT'], 'QUERY'],
    ['/tickets/cancel', 'POST', [], 'LOGIN'],
    ['/tickets/rerun', 'POST', ['EXEC_SCRIPT'], 'FEAT'],
    ['/upload/index', 'GET', ['UPLOAD_ACCESS'], 'FEAT'],
    ['/upload/mkdir', 'POST', ['UPLOAD_ACCESS'], 'FEAT'],
    ['/upload/send', 'POST', ['UPLOAD_ACCESS'], 'FEAT'],
    ['/upload/download', 'GET', ['UPLOAD_ACCESS'], 'FEAT'],
    ['/upload/download_zip', 'GET', ['UPLOAD_ACCESS'], 'FEAT'],
    ['/upload/delete', 'POST', ['UPLOAD_ACCESS'], 'FEAT'],
];

const APP_PATH = new URL(BASE_URL).pathname.replace(/\/$/, '');

// Funcionalidades de um perfil do seed (DEFAULT_PROFILES de ddl_builder.py, lido da instalacao).
function seedProfileFeatures(name) {
    const ddl = dfs.readFileSync(path.join(APP, 'src', 'sss', 'persistence', 'ddl_builder.py'), 'utf8');
    const block = (ddl.match(/^DEFAULT_PROFILES = \(([\s\S]*?)^\)/m) || [])[1] || '';
    const m = block.match(new RegExp('\\("' + name + '",\\s*"[^"]*",\\s*"[YN]",\\s*\\(([^)]*)\\)'));
    return m ? m[1].split(',').map((x) => x.trim().replace(/"/g, '')).filter(Boolean) : null;
}

// POST pelo navegador, com a sessao do usuario logado. token: 'valid' (o da pagina), 'none' ou 'wrong'.
async function browserPost(route, token, fields) {
    return page.evaluate(async (url, mode, extra) => {
        const meta = document.querySelector('meta[name="csrf-token"]');
        const valid = meta ? meta.content : '';
        const body = new URLSearchParams(extra || {});
        const headers = { 'Content-Type': 'application/x-www-form-urlencoded' };
        if (mode === 'valid') { body.set('_csrf', valid); headers['X-CSRF-Token'] = valid; }
        if (mode === 'wrong') { body.set('_csrf', 'token-invalido-' + valid); }
        const r = await fetch(url, { method: 'POST', credentials: 'same-origin', headers, body: body.toString(), redirect: 'manual' });
        return { status: r.status, text: (await r.text()).slice(0, 2000) };
    }, APP_PATH + route, token, fields);
}

// POST fora do navegador (Node), com o cookie da sessao e o Origin escolhido (o navegador nao deixa forjar).
async function nodePost(route, origin, withToken) {
    const http = require(BASE_URL.startsWith('https') ? 'https' : 'http');
    const cookies = (await page.cookies()).map((c) => `${c.name}=${c.value}`).join('; ');
    const token = await page.evaluate(() => { const m = document.querySelector('meta[name="csrf-token"]'); return m ? m.content : ''; });
    const body = withToken ? `_csrf=${encodeURIComponent(token)}` : '';
    const headers = { 'Content-Type': 'application/x-www-form-urlencoded', 'Content-Length': Buffer.byteLength(body), Cookie: cookies };
    if (origin) headers.Origin = origin;
    return new Promise((resolve) => {
        const req = http.request(BASE_URL + route, { method: 'POST', headers }, (res) => {
            res.resume();
            res.on('end', () => resolve(res.statusCode));
        });
        req.on('error', (e) => resolve('erro ' + e.message));
        req.end(body);
    });
}

async function deniedSweep(user, funcs, kinds) {
    const lacks = (r) => r[2].length > 0 && !r[2].some((f) => funcs.includes(f));
    const targets = ROUTE_GUARDS.filter((r) => kinds.includes(r[3]) && lacks(r));
    const failGet = [];
    const failPost = [];
    for (const [route, method] of targets) {
        if (method === 'GET') {
            const st = await go(route);
            if (st !== 403 || !(await has('Você não tem permissão'))) failGet.push(`${route} → ${st}`);
        }
    }
    await go('/default/index');
    for (const [route, method] of targets) {
        if (method === 'POST') {
            const r = await browserPost(route, 'valid', {});
            if (r.status !== 403) failPost.push(`${route} → ${r.status}`);
        }
    }
    const nGet = targets.filter((r) => r[1] === 'GET').length;
    const nPost = targets.length - nGet;
    check(`${user}: 403 por GET nas ${nGet} rotas sem permissão`, nGet > 0 && failGet.length === 0, failGet.join('; ') || targets.filter((r) => r[1] === 'GET').map((r) => r[0]).join(' '));
    // QUERY tem uma rota de escrita (exec_groups/cancel, CR-042 G5); o POST so e conferido quando ha alguma.
    if (nPost > 0) check(`${user}: 403 por POST com CSRF válido nas ${nPost} rotas de escrita sem permissão`, failPost.length === 0, failPost.join('; ') || targets.filter((r) => r[1] === 'POST').map((r) => r[0]).join(' '));
}

CTS['CT-37'] = async () => {
    begin('CT-37', 'Segurança transversal: 403 por rota e perfil, 405, CSRF, Origin e cabeçalhos');
    const operador = seedProfileFeatures('OPERADOR');
    const consulta = seedProfileFeatures('CONSULTA');
    check('Perfis do seed lidos da instalação (OPERADOR e CONSULTA)', !!operador && !!consulta, `${operador} | ${consulta}`);
    if (!operador || !consulta) return;
    note(`Tabela de ${ROUTE_GUARDS.length} rotas (método e funcionalidade de cada uma, tirada dos controllers).`);
    // (1) 403 em GET e POST para cada perfil de teste, conforme a matriz de cada um
    for (const [user, funcs] of [['op.prod', operador], ['consulta', consulta], [USR_RESTRITO, RESTRITO_FUNCS]]) {
        await login(user);
        await deniedSweep(user, funcs, ['FEAT']);
    }
    await login('op.prod');
    await go('/admin_users/index');
    await snap('Acesso direto a uma tela de administração sem permissão: 403');
    // (2) Rotas de consulta (VIEW_LOGS ou EXEC_SCRIPT): perfil restrito sem as duas, temporariamente
    await login('admin');
    const prf = await restritoProfileId();
    try {
        await setMatrix(prf, { funcs: RESTRITO_FUNCS.filter((f) => f !== 'VIEW_LOGS' && f !== 'EXEC_SCRIPT') });
        await login(USR_RESTRITO);
        await deniedSweep(`${USR_RESTRITO} sem VIEW_LOGS e EXEC_SCRIPT`, RESTRITO_FUNCS.filter((f) => f !== 'VIEW_LOGS' && f !== 'EXEC_SCRIPT'), ['QUERY']);
    } finally {
        await login('admin');
        await setMatrix(prf, { funcs: RESTRITO_FUNCS });
    }
    check(`Matriz do ${PRF_RESTRITO} restaurada`, sameSet(await matrixChecked(prf, 'funcs'), RESTRITO_FUNCS));
    // (3) 405: rota de escrita aberta por GET (admin, que tem todas as permissões)
    const fail405 = [];
    const postRoutes = ROUTE_GUARDS.filter((r) => r[1] === 'POST');
    for (const [route] of postRoutes) {
        const st = await go(route);
        if (st !== 405) fail405.push(`${route} → ${st}`);
    }
    check(`405 por GET nas ${postRoutes.length} rotas de escrita`, fail405.length === 0, fail405.join('; '));
    await go('/default/index');
    const r405 = await browserPost('/admin_users/index', 'valid', {});
    check('405 por POST com CSRF válido numa tela de consulta (/admin_users/index)', r405.status === 405, 'HTTP ' + r405.status);
    // (4) CSRF: sem token e com token errado, em rotas representativas, sem gravar nada
    const csrfRoutes = ['/tickets/cancel', '/admin_users/save', '/admin_profiles/save_matrix', '/upload/send', '/audit/export', '/default/logout'];
    for (const mode of ['none', 'wrong']) {
        const fails = [];
        for (const route of csrfRoutes) {
            const r = await browserPost(route, mode, {});
            if (r.status !== 403) fails.push(`${route} → ${r.status}`);
        }
        check(`POST ${mode === 'none' ? 'sem token CSRF' : 'com token CSRF errado'} recusado (403) em ${csrfRoutes.length} rotas`, fails.length === 0, fails.join('; '));
    }
    check('A sessão continua válida depois das recusas (o logout sem token não saiu)', (await go('/default/index')) === 200 && !page.url().includes('/default/login'));
    // (5) Origin: externo e ausente (sem Referer), com o token valido
    const extOrigin = await nodePost('/admin_users/save', 'http://site-externo.invalid', true);
    check('POST com Origin externo e token válido: 403', extOrigin === 403, 'HTTP ' + extOrigin);
    const noOrigin = await nodePost('/admin_users/save', null, true);
    check('POST sem Origin e sem Referer, com token válido: 403', noOrigin === 403, 'HTTP ' + noOrigin);
    const ownOrigin = await nodePost('/admin_users/index', new URL(BASE_URL).origin, true);
    check('Controle: mesmo POST com o Origin do próprio site passa da guarda (405 da rota de consulta)', ownOrigin === 405, 'HTTP ' + ownOrigin);
    // (6) Cabecalhos de seguranca na pagina logada
    const headers = await page.evaluate(async (u) => {
        const r = await fetch(u, { credentials: 'same-origin' });
        const h = {};
        for (const k of ['content-security-policy', 'x-content-type-options', 'x-frame-options', 'referrer-policy', 'cache-control']) h[k] = r.headers.get(k) || '';
        return h;
    }, APP_PATH + '/default/index');
    const csp = headers['content-security-policy'];
    check('CSP sem inline: script-src e style-src só do próprio site, frame-ancestors none',
        csp.includes("script-src 'self'") && csp.includes("style-src 'self'") && csp.includes("frame-ancestors 'none'") && !csp.includes('unsafe-inline'), csp);
    check('X-Content-Type-Options nosniff, X-Frame-Options DENY e Referrer-Policy same-origin',
        headers['x-content-type-options'] === 'nosniff' && headers['x-frame-options'] === 'DENY' && headers['referrer-policy'] === 'same-origin', JSON.stringify(headers));
    check('Página logada com Cache-Control no-store', headers['cache-control'].includes('no-store'), headers['cache-control']);
    // HTML como o servidor envia (o DOM conta estilos postos por JS, que a CSP permite pelo CSSOM).
    const inlineFails = [];
    for (const route of ['/default/index', '/tickets/index', '/admin_users/index', '/admin_agent_envs/index', '/audit/index', '/upload/index', '/script_files/index', '/schedules/index']) {
        const html = await page.evaluate(async (u) => (await fetch(u, { credentials: 'same-origin' })).text(), APP_PATH + route);
        const scripts = (html.match(/<script(?![^>]*\bsrc=)[^>]*>\s*\S/gi) || []).length;
        const styles = (html.match(/<[a-z][^>]*\sstyle\s*=/gi) || []).length;
        const events = (html.match(/<[a-z][^>]*\son[a-z]+\s*=/gi) || []).length;
        if (scripts || styles || events) inlineFails.push(`${route}: script=${scripts} style=${styles} evento=${events}`);
    }
    check('HTML de 8 telas sem script inline, sem style= e sem evento inline (CSP)', inlineFails.length === 0, inlineFails.join('; '));
};

// CT-38 (H2): auditoria minuciosa. O caso faz as proprias acoes, em registros HOMOLOG_<data>_AUD, e confere
// cada linha pela tela de Auditoria (mais nova primeiro): login e logout, bloqueio e desbloqueio, o padrao dos
// cadastros (README §4.4: CREATE so com os campos preenchidos, UPDATE campo: antigo -> novo em ASCII (D-H2a), gravar sem mudanca
// nao audita, DEACTIVATE e reativacao como UPDATE), a excecao dos Parametros Compartilhados (ACTIVATE e DELETE,
// decisao H-2), PERM_UPDATE, AGENT_START dos agentes no ar e a ausencia de auditoria nas telas de consulta.
async function auditRows(filters) {
    const qs = new URLSearchParams(Object.assign({ size: '100' }, filters)).toString();
    await go('/audit/index?' + qs);
    return page.$$eval('table.sss-table tbody tr', (trs) => trs.filter((tr) => tr.querySelectorAll('td').length >= 7)
        .map((tr) => {
            const td = Array.from(tr.querySelectorAll('td'));
            const code = td[2].querySelector('.sss-mono');
            const link = td[4].querySelector('a');
            return {
                actor: td[1].innerText.trim(), action: code ? code.innerText.trim() : td[2].innerText.trim(),
                entity: td[3].innerText.trim(), id: td[4].innerText.trim(), link: link ? link.getAttribute('href') : '',
                detail: td[6].innerText.replace(/\s*ver mais\s*$/, '').trim(),
            };
        }));
}

// Linhas novas: a lista vem da mais nova para a mais antiga, e o mesmo filtro so ganha linhas no topo. Conta-se
// pela quantidade (linhas iguais, como dois LOGIN_OK, nao se distinguem pelo texto); o filtro do caso fica abaixo
// das 100 linhas da pagina.
function newRows(after, before) {
    return after.slice(0, Math.max(0, after.length - before.length));
}

const AUD_DAYS_AGO = (n) => new Date(Date.now() - n * 86400000).toISOString().slice(0, 10);

CTS['CT-38'] = async () => {
    begin('CT-38', 'Auditoria minuciosa: login, padrão dos cadastros, Parâmetros Compartilhados, permissões e agentes');
    const usr = (state.restrito && state.restrito.user) ||
        await (async () => { await login('admin'); return idFromList(`/admin_users/index?login=${USR_RESTRITO}`, USR_RESTRITO, '/admin_users/form/'); })();
    check(`Usuário ${USR_RESTRITO} do PREPARO encontrado`, !!usr, usr ? '#' + usr : 'ausente');
    if (!usr) return;
    const loginFilter = { actor: USR_RESTRITO, entity: 'tbsss_users', date_from: AUD_DAYS_AGO(0) };  // so o dia: abaixo das 100 linhas

    // (1) Login, logout, bloqueio e desbloqueio
    await login('admin');
    const loginBefore = await auditRows(loginFilter);
    check(`${USR_RESTRITO} entra com a senha certa (zera as tentativas)`, await login(USR_RESTRITO));
    await clickText('form[action*="/default/logout"] button', 'Sair', { navigate: true });
    await login(USR_RESTRITO, 'senha-errada-ct38');
    const ghost = `hml${RUN}.inexistente`;  // login valido tem de 3 a 30 caracteres [a-z0-9._-]; fora disso o ator e '?'
    await login(ghost, 'senha-errada-ct38');
    await login('admin');
    let rows = newRows(await auditRows(loginFilter), loginBefore);
    const acts = rows.map((r) => r.action).reverse();
    check('LOGIN_OK, LOGOUT e LOGIN_FAILED do usuário, nesta ordem', JSON.stringify(acts) === JSON.stringify(['LOGIN_OK', 'LOGOUT', 'LOGIN_FAILED']),
        acts.join(' → '));
    check(`Linhas de login na entidade Usuários com o id do ${USR_RESTRITO}`, rows.length === 3 && rows.every((r) => r.id === String(usr)),
        rows.map((r) => `${r.action}:${r.entity}#${r.id}`).join(' '));
    const failed = rows.find((r) => r.action === 'LOGIN_FAILED');
    check('Falha com o motivo e sem a senha digitada', !!failed && failed.detail.includes('senha incorreta') && !failed.detail.includes('senha-errada-ct38'),
        failed ? failed.detail : 'sem linha');
    const ghostRows = await auditRows({ actor: ghost, action: 'LOGIN_FAILED' });
    check('Login inexistente: LOGIN_FAILED sem ID, "usuario inexistente"', ghostRows.length >= 1 && ghostRows[0].id === '-' &&
        ghostRows[0].detail.includes('usuario inexistente'), ghostRows[0] ? `${ghostRows[0].id} ${ghostRows[0].detail}` : 'sem linha');
    await auditRows({ actor: USR_RESTRITO });
    await snap(`Auditoria: entrada, saída e senha errada do ${USR_RESTRITO}`, { full: true });

    const lockBefore = await auditRows(loginFilter);
    for (let i = 0; i < 5; i++) await login(USR_RESTRITO, 'senha-errada-ct38');
    await expectText('Depois de 5 falhas a conta fica bloqueada', 'Houve muitas tentativas com a senha errada.');
    await login('admin');
    rows = newRows(await auditRows(loginFilter), lockBefore);
    const nFail = rows.filter((r) => r.action === 'LOGIN_FAILED').length;
    const lock = rows.find((r) => r.action === 'LOGIN_LOCKED');
    // A falha que bloqueia pode ja vir recusada pela trava: conta-se de 4 a 5 LOGIN_FAILED e um LOGIN_LOCKED.
    check('5 senhas erradas: LOGIN_FAILED de cada tentativa e um LOGIN_LOCKED', nFail >= 4 && !!lock &&
        rows.filter((r) => r.action === 'LOGIN_LOCKED').length === 1, `${nFail} LOGIN_FAILED; ${lock ? lock.detail : 'sem LOGIN_LOCKED'}`);
    await go(`/admin_users/form/${usr}`);
    await clickText('button', 'Desbloquear');
    await confirmModal();
    await expectText('Desbloqueio pelo administrador', `Usuário ${USR_RESTRITO} desbloqueado.`);
    const unlock = (await auditRows({ entity: 'tbsss_users', entity_id: String(usr), action: 'UPDATE', actor: 'admin' }))[0];
    check('Desbloqueio auditado como UPDATE do admin, "desbloqueado (failed_attempts…)"', !!unlock && unlock.detail.includes('desbloqueado') &&
        unlock.detail.includes('failed_attempts'), unlock ? unlock.detail : 'sem linha');
    check(`${USR_RESTRITO} volta a entrar depois do desbloqueio`, await login(USR_RESTRITO));

    // (2) Padrao dos cadastros, num parametro proprio
    await login('admin');
    const code = `${STAMP.toLowerCase()}_aud_${RUN}`;
    let pid = await idFromList(`/admin_parameters/index?code=${code}`, code, '/admin_parameters/form/');
    if (!pid) {
        await go('/admin_parameters/form');
        await fill('#field-code', code);
        await fill('#field-label', 'Auditoria CT-38');
        await fill('#field-component_type', 'TEXT');
        await submit('/admin_parameters/save');
        await expectText('Parâmetro do caso incluído', 'Parâmetro salvo com sucesso.');
        pid = await idFromList(`/admin_parameters/index?code=${code}`, code, '/admin_parameters/form/');
    } else {
        note(`Parâmetro ${code} já existia (caso repetido): a inclusão não é conferida de novo.`);
    }
    check(`Parâmetro ${code} com id`, !!pid, pid ? '#' + pid : 'ausente');
    if (!pid) return;
    const prmFilter = { entity: 'tbsss_parameters', entity_id: String(pid) };
    const created = (await auditRows(Object.assign({ action: 'CREATE' }, prmFilter)))[0];
    check('CREATE só com os campos preenchidos (sem description, default_value, validation_regex nem options_json)',
        !!created && created.detail.includes(`code: ${code}`) && created.detail.includes('label: Auditoria CT-38') &&
        !/description:|default_value:|validation_regex:|options_json:/.test(created.detail), created ? created.detail : 'sem linha');
    await go(`/admin_parameters/form/${pid}`);
    const label0 = await page.$eval('#field-label', (e) => e.value);
    const label1 = label0 === 'Auditoria CT-38' ? 'Auditoria CT-38 alterada' : 'Auditoria CT-38';
    await fill('#field-label', label1);
    await submit('/admin_parameters/save');
    const upd = (await auditRows(Object.assign({ action: 'UPDATE' }, prmFilter)))[0];
    check('UPDATE com "label: antigo -> novo" (seta ASCII) e só o campo alterado',
        !!upd && upd.detail === `label: ${label0} -> ${label1}`, upd ? upd.detail : 'sem linha');
    const beforeSame = await auditRows(prmFilter);
    await go(`/admin_parameters/form/${pid}`);
    await submit('/admin_parameters/save');
    const afterSame = await auditRows(prmFilter);
    check('Gravar sem mudança não audita', newRows(afterSame, beforeSame).length === 0, `${newRows(afterSame, beforeSame).length} linha(s) nova(s)`);
    await go(`/admin_parameters/form/${pid}`);
    if (await hasButton('Reativar')) { await clickText('button', 'Reativar'); await confirmModal(); await go(`/admin_parameters/form/${pid}`); }
    await clickText('button', 'Desativar');
    await confirmModal();
    await expectText('Parâmetro desativado', `Parâmetro ${code} desativado.`);
    const deact = (await auditRows(Object.assign({ action: 'DEACTIVATE' }, prmFilter)))[0];
    check('DEACTIVATE com "active: Y -> N"', !!deact && deact.detail.includes('active: Y -> N'), deact ? deact.detail : 'sem linha');
    await go(`/admin_parameters/form/${pid}`);
    await clickText('button', 'Reativar');
    await confirmModal();
    await expectText('Parâmetro reativado', `Parâmetro ${code} reativado.`);
    const react = (await auditRows(Object.assign({ action: 'UPDATE' }, prmFilter)))[0];
    check('Reativação como UPDATE com "active: N -> Y" (sem ação própria nos cadastros)', !!react && react.detail.includes('active: N -> Y'),
        react ? react.detail : 'sem linha');
    rows = await auditRows(prmFilter);
    check('Detalhes do parâmetro sem "¿" (separador em ASCII, decisão D-H2a)', rows.length > 0 && rows.every((r) => !r.detail.includes('¿')),
        rows.map((r) => r.detail).join(' | ').slice(0, 300));
    check('Filtro por entidade e ID mostra só o parâmetro, com o link para a tela dele',
        rows.length >= 4 && rows.every((r) => r.id === String(pid) && r.link.includes(`/admin_parameters/form/${pid}`)), `${rows.length} linha(s)`);
    await snap(`Auditoria do parâmetro ${code}: inclusão, alteração, desativação e reativação`, { full: true });
    await go(`/admin_parameters/form/${pid}`);
    await clickText('button', 'Desativar');
    await confirmModal();
    note(`O parâmetro ${code} fica inativo, sem vínculo com scripts, como evidência.`);

    // (3) Excecao dos Parametros Compartilhados: ACTIVATE e DELETE
    const group = `${STAMP}_AUD_${RUN}`;
    const listPath = `/admin_param_records/index?group_code=${encodeURIComponent(group)}`;
    let rid = await idFromList(listPath, group, '/admin_param_records/form/');
    try {
        if (!rid) {
            await go('/admin_param_records/form');
            await fill('#field-group_code', group);
            await fill('#field-sort_order', '10');
            await fill('#field-active', 'Y');
            await fill('#field-val_01', 'CT38');
            await submit('/admin_param_records/save');
            await expectText('Registro compartilhado do caso incluído', 'Registro de parâmetro compartilhado salvo com sucesso.');
            rid = await idFromList(listPath, group, '/admin_param_records/form/');
        }
        check(`Registro compartilhado ${group} com id`, !!rid, rid ? '#' + rid : 'ausente');
        if (!rid) return;
        await go(listPath);
        await clickText('table tbody button', 'Desativar');
        await confirmModal();
        await go(listPath);
        await clickText('table tbody button', 'Reativar');
        await confirmModal();
        await go(listPath);
        await clickText('table tbody button', 'Excluir');
        await confirmModal();
        check('Registro excluído da lista', !(await idFromList(listPath, group, '/admin_param_records/form/')));
        rows = await auditRows({ entity: 'tbsss_param_records', entity_id: String(rid) });
        const seq = rows.map((r) => r.action).reverse();
        check('CREATE, DEACTIVATE, ACTIVATE e DELETE, nesta ordem, na entidade do registro',
            JSON.stringify(seq.slice(-4)) === JSON.stringify(['CREATE', 'DEACTIVATE', 'ACTIVATE', 'DELETE']), seq.join(' → '));
        const by = (a) => (rows.find((r) => r.action === a) || {}).detail || '';
        check('Detalhes resumidos: cadastrado, desativado, reativado e excluido',
            by('CREATE').includes('Registro de parametro compartilhado cadastrado') && by('DEACTIVATE').includes('desativado') &&
            by('ACTIVATE').includes('reativado') && by('DELETE').includes('excluido') && by('DELETE').includes(`id=${rid}`),
            ['CREATE', 'DEACTIVATE', 'ACTIVATE', 'DELETE'].map((a) => `${a}: ${by(a)}`).join(' | '));
        await snap('Auditoria dos Parâmetros Compartilhados: ACTIVATE e DELETE próprios (decisão H-2)', { full: true });
        rid = null;
    } finally {
        if (rid) {
            await login('admin');
            await go(listPath);
            if (await clickText('table tbody button', 'Excluir')) await confirmModal();
        }
    }

    // (4) PERM_UPDATE: tira e devolve uma funcionalidade do perfil restrito
    const prf = await restritoProfileId();
    const permBefore = await auditRows({ entity: 'tbsss_profiles', entity_id: String(prf), action: 'PERM_UPDATE' });
    try {
        await setMatrix(prf, { funcs: RESTRITO_FUNCS.filter((f) => f !== 'UPLOAD_ACCESS') });
    } finally {
        await setMatrix(prf, { funcs: RESTRITO_FUNCS });
    }
    check(`Matriz do ${PRF_RESTRITO} restaurada`, sameSet(await matrixChecked(prf, 'funcs'), RESTRITO_FUNCS));
    rows = newRows(await auditRows({ entity: 'tbsss_profiles', entity_id: String(prf), action: 'PERM_UPDATE' }), permBefore);
    check('Duas linhas PERM_UPDATE do admin no perfil, uma por gravação da matriz',
        rows.length === 2 && rows.every((r) => r.actor === 'admin' && r.id === String(prf) && r.detail.includes('UPLOAD_ACCESS')),
        rows.map((r) => r.detail).join(' | '));

    // (5) AGENT_START de cada agente no ar (ator SYSTEM:<agente>)
    const agents = Array.from(new Set(Object.values(AGENT_BY_ENV).concat([AGENT_ID]))).sort();
    for (const ag of agents) {
        const st = await auditRows({ actor: `SYSTEM:${ag}`, action: 'AGENT_START', date_from: AUD_DAYS_AGO(80) });
        check(`AGENT_START do ${ag} na entidade Agentes`, st.length >= 1 && st[0].entity === 'Agentes', st[0] ? `${st[0].detail}` : 'sem linha');
    }

    // (6) Telas de consulta nao gravam auditoria
    const readBefore = await auditRows({ actor: 'admin' });
    for (const p of ['/admin_users/index', '/admin_parameters/index', '/tickets/index', '/schedules/agenda', '/audit/agents', '/admin_param_records/index']) await go(p);
    const readNew = newRows(await auditRows({ actor: 'admin' }), readBefore);
    check('Abrir 6 telas de consulta (e a própria Auditoria) não grava linha', readNew.length === 0, readNew.map((r) => r.action).join(' '));

    // (7) Nenhum detalhe com senha ou token cifrado na trilha do caso
    const all = (await auditRows({ date_from: AUD_DAYS_AGO(0) })).map((r) => r.detail).join('\n');
    const secrets = [SEED_PASS, NEW_PASS].filter(Boolean);
    check('Trilha do dia sem senha nem token enc1:', !secrets.some((s) => all.includes(s)) && !/enc1:[A-Za-z0-9_-]{16,}/.test(all));
};

CTS['ENCERRAMENTO'] = async () => {
    begin('ENCERRAMENTO', 'Encerramento: regras da homologação pausadas (ficam como evidência, sem rodar) e usuário de teste desativado');
    await login('admin');
    await go(`/schedules/index?name=${STAMP}`);
    const ids = await page.$$eval('form[action*="/schedules/pause"] input[name="id"]', (es) => es.map((e) => e.value));
    for (const id of ids) {
        await go(`/schedules/index?name=${STAMP}`);
        await ruleAction(page, 'pause', id);
    }
    await go(`/schedules/index?name=${STAMP}`);
    const ativas = await page.$$eval('form[action*="/schedules/pause"]', (fs) => fs.length);
    check(`Regras ${STAMP}_* pausadas (${ids.length} nesta etapa)`, ativas === 0, ativas + ' ativa(s) restante(s)');
    await snap('Regras da homologação pausadas ao final', { full: true });
    // Massa propria: o usuario de teste fica inativo entre as rodadas (o PREPARO da proxima o reativa e redefine a
    // senha); o perfil restrito fica ativo, sem usuario ativo.
    const usr = (state.restrito && state.restrito.user) ||
        await idFromList(`/admin_users/index?login=${USR_RESTRITO}`, USR_RESTRITO, '/admin_users/form/');
    if (usr) {
        await go(`/admin_users/form/${usr}`);
        if (await hasButton('Desativar')) {
            await clickText('button', 'Desativar');
            await confirmModal();
        }
        await go(`/admin_users/form/${usr}`);
    }
    check(`Usuário de teste ${USR_RESTRITO} desativado ao final (o PREPARO da próxima rodada o reativa)`,
        !!usr && await hasButton('Reativar'), usr ? '#' + usr : 'não encontrado');
    await go('/admin_scripts/index?active=Y');
    check('Nenhum script de diagnóstico (diag_*) permanece ativo ao final', !(await text()).includes('diag_'));
    // SSS_ADMIN_RESET=seed: o admin volta a senha inicial do seed (instalacao que mantem os usuarios do seed na
    // senha inicial, ex.: o 3067, decisao 15). Sem a variavel, o admin fica com a senha escolhida.
    if (ADMIN_RESET_SEED && state.adminNew) {
        await login('admin');
        await go('/default/my_password');
        await fill('#field-current_password', NEW_PASS);
        await fill('#field-new_password', SEED_PASS);
        await fill('#field-confirmation', SEED_PASS);
        await submit('/default/my_password');
        const voltou = await has('Senha alterada com sucesso.');
        if (voltou) { state.adminNew = false; saveState(); }
        check('Senha do admin devolvida à senha inicial do seed (SSS_ADMIN_RESET=seed)', voltou);
        check('Login do admin com a senha inicial', await login('admin', SEED_PASS));
    }
};

// CT-39 (CR-040, fase C7): tela Configurações (MANAGE_SETTINGS). A tela lista todos os parâmetros do catálogo
// (settings_catalog.py da instalação), com o padrão do sistema dos não configurados; o caso grava e volta ao padrão
// o limite do Upload (GLOBAL upload_max_size_mb, relido pelo web em até 30 s, sem reiniciar; decisão D-C7c) e as
// execuções simultâneas do agente do GFPREPROD (max_parallel_jobs), confere a recusa fora da faixa, a gravação sem
// mudança, a auditoria SETTINGS_UPDATE e o 403 sem a funcionalidade. Só mexe em chaves que estavam sem cadastro
// e as devolve ao padrão no finally (no DEV, env_passthrough, connection_map e log_level podem estar cadastrados).
function settingsCatalog() {
    const src = dfs.readFileSync(path.join(APP, 'src', 'sss', 'config', 'settings_catalog.py'), 'utf8');
    const keys = { global: [], agent: [], web: [] };
    for (const m of src.matchAll(/_def\("([a-z_]+)",\s*KIND_(GLOBAL|AGENT|WEB)\b/g)) keys[m[2].toLowerCase()].push(m[1]);
    return keys;
}

// Linha da chave no quadro do escopo: [chave, padrão, em vigor, situação] (cabeçalho do quadro = título do grupo).
async function settingsRow(groupTitle, key) {
    return page.evaluate((title, k) => {
        for (const sec of document.querySelectorAll('section.sss-card')) {
            const h = sec.querySelector('h2');
            if (!h || h.innerText.trim().toLowerCase() !== title.toLowerCase()) continue;
            for (const tr of sec.querySelectorAll('tbody tr')) {
                const td = Array.from(tr.querySelectorAll('td'));
                const code = td[0] && td[0].querySelector('.sss-mono');
                if (code && code.innerText.trim() === k) {
                    return { def: td[1].innerText.trim(), value: td[2].innerText.trim(), status: td[3].innerText.trim() };
                }
            }
        }
        return null;
    }, groupTitle, key);
}

async function settingsGroupKeys(groupTitle) {
    return page.evaluate((title) => {
        for (const sec of document.querySelectorAll('section.sss-card')) {
            const h = sec.querySelector('h2');
            if (!h || h.innerText.trim().toLowerCase() !== title.toLowerCase()) continue;
            return Array.from(sec.querySelectorAll('tbody tr td:first-child .sss-mono')).map((e) => e.innerText.trim());
        }
        return null;
    }, groupTitle);
}

async function saveSetting(scope, key, value) {
    await go(`/admin_settings/form/${scope}/${key}`);
    const select = await page.$('select#field-value');
    if (select) await page.select('select#field-value', value);
    else await fill('#field-value', value);
    await submit('/admin_settings/save');
}

async function resetSetting(scope, key) {
    await go(`/admin_settings/form/${scope}/${key}`);
    if (!(await page.$('form[action*="/admin_settings/reset"]'))) return false;
    await submit('/admin_settings/reset');
    return true;
}

async function uploadLimitMb(dirId) {
    await go(`/upload/index?dir_id=${dirId}`);
    const m = (await text()).match(/limite: (\d+) MiB/);
    return m ? parseInt(m[1], 10) : null;
}

async function waitUploadLimit(dirId, wanted, timeoutS) {
    const until = Date.now() + timeoutS * 1000;
    let got = null;
    while (Date.now() < until) {
        got = await uploadLimitMb(dirId);
        if (got === wanted) return got;
        await sleep(5000);
    }
    return got;
}

CTS['CT-39'] = async () => {
    begin('CT-39', 'Configurações (CR-040): padrão sem cadastro, gravação, recusa, sem reiniciar, voltar ao padrão, auditoria e 403');
    const cat = settingsCatalog();
    const agent = agentOf('GFPREPROD');
    const GLOBAL_TITLE = 'Global (todos os processos)';
    const AGENT_TITLE = `Agente ${agent}`;
    const UP_KEY = 'upload_max_size_mb';
    const UP_DEFAULT = 15360;
    const UP_NEW = 7;
    const PJ_KEY = 'max_parallel_jobs';
    const PJ_NEW = '4';
    const audFilter = { action: 'SETTINGS_UPDATE', entity: 'tbsss_settings', date_from: AUD_DAYS_AGO(0) };
    await login('admin');

    // (1) Lista: todos os parâmetros do catálogo, com o padrão do sistema dos não configurados
    const st = await go('/admin_settings/index');
    check('admin abre Configurações (MANAGE_SETTINGS)', st === 200, 'status ' + st);
    await expectTextCI('Item Configurações no menu Administração', 'Configurações');
    await expectText('Texto da tela: o não configurado segue o padrão do sistema',
        'Um parâmetro que não for configurado segue o valor padrão do sistema');
    const gKeys = await settingsGroupKeys(GLOBAL_TITLE);
    const aKeys = await settingsGroupKeys(AGENT_TITLE);
    const missG = cat.global.filter((k) => !(gKeys || []).includes(k));
    const missA = cat.agent.filter((k) => !(aKeys || []).includes(k));
    check(`Quadro Global com as ${cat.global.length} chaves globais do catálogo`, !!gKeys && missG.length === 0,
        missG.length ? 'faltou: ' + missG.join(', ') : `${(gKeys || []).length} chaves`);
    check(`Quadro ${AGENT_TITLE} com as ${cat.agent.length} chaves por agente do catálogo`, !!aKeys && missA.length === 0,
        missA.length ? 'faltou: ' + missA.join(', ') : `${(aKeys || []).length} chaves`);
    const upRow = await settingsRow(GLOBAL_TITLE, UP_KEY);
    const pjRow = await settingsRow(AGENT_TITLE, PJ_KEY);
    const upFree = !!upRow && upRow.status.startsWith('Não configurado');
    const pjFree = !!pjRow && pjRow.status.startsWith('Não configurado');
    check(`${UP_KEY} sem cadastro: segue o padrão do sistema (${UP_DEFAULT})`,
        upFree && upRow.status.includes(`segue o padrão do sistema (${UP_DEFAULT})`) && upRow.value === String(UP_DEFAULT),
        upRow && `${upRow.value} | ${upRow.status}`);
    check(`${PJ_KEY} do ${agent} sem cadastro: segue o padrão do sistema`, pjFree, pjRow && `${pjRow.value} | ${pjRow.status}`);
    await snap('Configurações: parâmetros com o padrão do sistema', { full: true });
    if (!upFree || !pjFree) {
        note('Uma das chaves do caso já estava cadastrada: o caso não altera configuração do operador.');
        return;
    }
    const dirId = state.uploadDirId ||
        await idFromList('/admin_upload_dirs/index?code=CARGA_FISCAL', 'CARGA_FISCAL', '/admin_upload_dirs/form/');
    check('Diretório CARGA_FISCAL disponível para conferir o limite no Upload', !!dirId, dirId ? '#' + dirId : 'ausente');
    if (!dirId) return;
    const upBefore = await uploadLimitMb(dirId);
    check(`Upload mostra o limite padrão (${UP_DEFAULT} MiB)`, upBefore === UP_DEFAULT, upBefore);
    const audBefore = await auditRows(audFilter);
    try {
        // (2) Valor fora da faixa: recusado no campo, sem gravar nem auditar
        await saveSetting('GLOBAL', UP_KEY, '0');
        const err = await errorOf('value');
        check('Valor fora da faixa recusado no campo ("O mínimo é 1")', err.includes('mínimo é 1'), err);
        await expectText('Formulário mostra a faixa e o padrão do sistema', 'Faixa aceita', `Padrão do sistema: ${UP_DEFAULT}`);
        await snap('Configurações: valor fora da faixa recusado');
        // (3) Gravação e efeito sem reiniciar: o web relê em até 30 s e a tela Upload mostra o limite novo
        await saveSetting('GLOBAL', UP_KEY, String(UP_NEW));
        await expectText('Gravação salva', 'Configuração salva com sucesso.');
        await go('/admin_settings/index');
        const upSaved = await settingsRow(GLOBAL_TITLE, UP_KEY);
        check(`${UP_KEY} configurado com ${UP_NEW}, por admin`, !!upSaved && upSaved.value === String(UP_NEW) &&
            upSaved.status.startsWith('Configurado') && upSaved.status.includes('admin'), upSaved && `${upSaved.value} | ${upSaved.status}`);
        const upAfter = await waitUploadLimit(dirId, UP_NEW, 45);
        check(`Upload mostra o limite novo (${UP_NEW} MiB) em até 45 s, sem reiniciar o web`, upAfter === UP_NEW, upAfter);
        await snap(`Upload: limite de ${UP_NEW} MiB lido da configuração, sem reiniciar`);
        // (4) Gravar o mesmo valor: aviso, sem nova linha de auditoria
        await saveSetting('GLOBAL', UP_KEY, String(UP_NEW));
        await expectText('Gravar o mesmo valor só avisa', 'Nenhuma alteração: o valor já era este.');
        // (5) Chave por agente
        await saveSetting(agent, PJ_KEY, PJ_NEW);
        await expectText(`${PJ_KEY} do ${agent} salvo`, 'Configuração salva com sucesso.');
    } finally {
        // (6) Voltar ao padrão (sempre): as duas chaves sem cadastro de novo
        await login('admin');
        const r1 = await resetSetting('GLOBAL', UP_KEY);
        const r2 = await resetSetting(agent, PJ_KEY);
        note(`Volta ao padrão no finally: ${UP_KEY} ${r1 ? 'feita' : 'sem cadastro'}; ${PJ_KEY} do ${agent} ${r2 ? 'feita' : 'sem cadastro'}.`);
    }
    await expectText('Voltar ao padrão confirma', 'O parâmetro voltou ao padrão do sistema.');
    await go('/admin_settings/index');
    const upBack = await settingsRow(GLOBAL_TITLE, UP_KEY);
    const pjBack = await settingsRow(AGENT_TITLE, PJ_KEY);
    check('As duas chaves voltam a "Não configurado"', !!upBack && !!pjBack &&
        upBack.status.startsWith('Não configurado') && pjBack.status.startsWith('Não configurado'),
        `${upBack && upBack.status} | ${pjBack && pjBack.status}`);
    const upEnd = await waitUploadLimit(dirId, UP_DEFAULT, 45);
    check(`Upload volta ao limite padrão (${UP_DEFAULT} MiB) sem reiniciar`, upEnd === UP_DEFAULT, upEnd);
    await go(`/admin_settings/form/GLOBAL/${UP_KEY}`);
    const already = await page.$('form[action*="/admin_settings/reset"]');
    check('Sem cadastro, o formulário não oferece "Voltar ao padrão"', !already);

    // (7) Auditoria: SETTINGS_UPDATE com antes -> depois, seta ASCII, sem linha para a gravação sem mudança
    const aud = newRows(await auditRows(audFilter), audBefore);
    const details = aud.map((r) => r.detail);
    const want = [
        `GLOBAL ${UP_KEY}: padrao (${UP_DEFAULT}) -> ${UP_NEW}`,
        `${agent} ${PJ_KEY}: padrao (`,
        `GLOBAL ${UP_KEY}: ${UP_NEW} -> padrao (${UP_DEFAULT})`,
        `${agent} ${PJ_KEY}: ${PJ_NEW} -> padrao (`,
    ];
    const missing = want.filter((w) => !details.some((d) => d.includes(w)));
    check('Auditoria SETTINGS_UPDATE: gravação e volta ao padrão das duas chaves, com a seta ->', missing.length === 0,
        missing.length ? 'faltou: ' + missing.join(' | ') : details.join(' || '));
    check('Exatamente 4 linhas novas (recusa e gravação sem mudança não auditam)', aud.length === 4, `${aud.length} linha(s)`);
    check('Ator admin e entidade Configurações em todas as linhas',
        aud.length > 0 && aud.every((r) => r.actor.includes('admin') && r.entity.includes('Configurações')),
        aud.map((r) => `${r.actor}/${r.entity}`).join(', '));
    check('Detalhes sem "¿" e sem enc1:', details.every((d) => !d.includes('¿') && !d.includes('enc1:')));
    await snap('Auditoria: Configurações (SETTINGS_UPDATE)');

    // (8) RBAC: sem MANAGE_SETTINGS, 403 por GET e por POST (CSRF válido), sem o item no menu
    for (const user of ['op.prod', 'consulta', USR_RESTRITO]) {
        await login(user);
        const g = await go('/admin_settings/index');
        await go('/default/index');
        const p = await browserPost('/admin_settings/save', 'valid', { scope: 'GLOBAL', key: UP_KEY, value: '9' });
        check(`${user} sem MANAGE_SETTINGS: 403 no GET e no POST`, g === 403 && p.status === 403, `GET ${g} / POST ${p.status}`);
        await expectNoTextCI(`${user} sem o item Configurações no menu`, 'Configurações');
    }
    await login('op.prod');
    await go('/admin_settings/index');
    await snap('Configurações: 403 para o op.prod');
    await login('admin');
    await go('/admin_settings/index');
    const upCheck = await settingsRow(GLOBAL_TITLE, UP_KEY);
    check('O POST negado não gravou (limite segue sem cadastro)', !!upCheck && upCheck.status.startsWith('Não configurado'),
        upCheck && upCheck.status);
    note(`As configurações ficam em tbsss_settings; sem cadastro vale o padrão do catálogo. O web relê a cada 30 s e o agente a cada ciclo (CR-040, C5). O caso usou ${UP_KEY} (GLOBAL) e ${PJ_KEY} do ${agent}, devolvidos ao padrão.`);
};

// CT-40 (CR-043, fase M2): documentos em HTML na tela. O manual do usuário abre para todo usuário autenticado;
// README e AGENTS só com VIEW_TECH_DOCS (no seed, só o ADMINISTRADOR). O caso confere o menu Ajuda, a leitura
// (título, data do arquivo, sumário com âncoras que existem, tabelas e código), o HTML do documento como o
// servidor envia (só as marcas e os atributos da lista fechada, sem script, style= nem evento, links só internos),
// os métodos (HEAD aceito, POST 405), a rota inexistente (404), o Cache-Control no-store e o 403 sem a
// funcionalidade. O caso só lê: nenhum arquivo nem registro é alterado.
// CR-044 (fase I4): o manual traz as capturas da homologação (docs/manual/img/, rota /docs/image/<nome>). O caso
// confere que a imagem carrega na tela, que todo src aponta para a rota e responde, os cabeçalhos (image/png,
// nosniff, cache privado), o 404 para nome inválido, o 405 por POST, o login exigido e que README e AGENTS não
// têm imagem. Sem captura nova: a numeração global das figuras, citada pelo manual, não muda.
const DOC_TAGS = ['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'ul', 'ol', 'li', 'table', 'thead', 'tbody', 'tr', 'th', 'td',
    'pre', 'code', 'blockquote', 'hr', 'strong', 'em', 'a', 'span', 'img'];
const DOC_ATTRS = ['id', 'href', 'class', 'src', 'alt', 'loading'];

// GET fora do navegador (Node), com ou sem o cookie da sessão, sem seguir redirecionamento.
async function nodeGet(route, withCookie) {
    const http = require(BASE_URL.startsWith('https') ? 'https' : 'http');
    const headers = {};
    if (withCookie) headers.Cookie = (await page.cookies()).map((c) => `${c.name}=${c.value}`).join('; ');
    return new Promise((resolve) => {
        const req = http.request(BASE_URL + route, { method: 'GET', headers }, (res) => {
            res.resume();
            res.on('end', () => resolve({ status: res.statusCode, location: res.headers.location || '' }));
        });
        req.on('error', (e) => resolve({ status: 'erro ' + e.message, location: '' }));
        req.end();
    });
}

// Pedido de imagem pelo navegador (com a sessão): status, cabeçalhos e tamanho recebido.
async function imageFetch(url, method) {
    return page.evaluate(async (u, m) => {
        const r = await fetch(u, { method: m, credentials: 'same-origin', redirect: 'manual' });
        const body = m === 'GET' ? (await r.arrayBuffer()).byteLength : 0;
        const h = (k) => r.headers.get(k) || '';
        return { status: r.status, type: h('content-type'), nosniff: h('x-content-type-options'), cache: h('cache-control'),
            length: h('content-length'), disposition: h('content-disposition'), body };
    }, url, method);
}

async function docHtmlAudit(route) {
    const html = await page.evaluate(async (u) => (await fetch(u, { credentials: 'same-origin' })).text(), APP_PATH + route);
    const m = html.match(/<article class="sss-card sss-doc">([\s\S]*?)<\/article>/);
    const body = m ? m[1] : '';
    const bad = new Set();
    for (const t of body.matchAll(/<\/?([a-zA-Z0-9]+)([^>]*)>/g)) {
        const tag = t[1].toLowerCase();
        if (!DOC_TAGS.includes(tag)) bad.add('<' + tag + '>');
        for (const a of t[2].matchAll(/\s([a-zA-Z-]+)\s*=/g)) if (!DOC_ATTRS.includes(a[1].toLowerCase())) bad.add(a[1] + '=');
    }
    const hrefs = Array.from(body.matchAll(/href="([^"]*)"/g)).map((h) => h[1]);
    const outside = hrefs.filter((h) => !h.startsWith('#') && !h.startsWith(APP_PATH + '/docs/'));
    const imgs = Array.from(body.matchAll(/<img\s[^>]*src="([^"]*)"/g)).map((h) => h[1]);
    const imgOutside = imgs.filter((h) => !h.startsWith(APP_PATH + '/docs/image/'));
    const inline = {
        script: (html.match(/<script(?![^>]*\bsrc=)[^>]*>\s*\S/gi) || []).length,
        style: (html.match(/<[a-z][^>]*\sstyle\s*=/gi) || []).length,
        event: (html.match(/<[a-z][^>]*\son[a-z]+\s*=/gi) || []).length,
    };
    return { found: !!m, size: body.length, bad: Array.from(bad), outside, inline, imgs, imgOutside };
}

// Âncoras do sumário e do texto: cada href="#x" tem um elemento com id x na página.
async function docAnchors() {
    return page.evaluate(() => {
        const links = Array.from(document.querySelectorAll('.sss-doc-toc a[href^="#"], article.sss-doc a[href^="#"]'));
        const broken = links.map((a) => decodeURIComponent(a.getAttribute('href').slice(1)))
            .filter((id) => !document.getElementById(id));
        return { total: links.length, toc: document.querySelectorAll('.sss-doc-toc a').length, broken };
    });
}

async function docShape() {
    return page.evaluate(() => {
        const art = document.querySelector('article.sss-doc');
        const bar = Array.from(document.querySelectorAll('nav.sss-doc-bar a')).map((a) => a.innerText.trim());
        const cur = document.querySelector('nav.sss-doc-bar a[aria-current="page"]');
        return {
            title: (document.querySelector('h1.sss-page-title') || {}).innerText || '',
            sub: (document.querySelector('.sss-page-sub') || {}).innerText || '',
            tables: art ? art.querySelectorAll('table').length : 0,
            pres: art ? art.querySelectorAll('pre').length : 0,
            // ** dentro de código (pre e code, como **kwargs e o glob **) é texto legítimo; fora dele seria ênfase não convertida.
            stars: art ? (() => {
                const c = art.cloneNode(true);
                c.querySelectorAll('pre, code').forEach((e) => e.remove());
                return (c.textContent.match(/\*\*/g) || []).length;
            })() : -1,
            bar, current: cur ? cur.innerText.trim() : '',
        };
    });
}

CTS['CT-40'] = async () => {
    begin('CT-40', 'Documentos na tela (CR-043): manual para todos, README e AGENTS com VIEW_TECH_DOCS, HTML seguro e 403');
    const DOCS = [
        ['/docs/manual', 'Manual do usuário'],
        ['/docs/readme', 'README (especificação)'],
        ['/docs/agents', 'AGENTS (regras de código)'],
    ];
    let manualImgs = [];
    // (1) admin: menu Ajuda com os dois itens e os três documentos, com a barra de troca
    await login('admin');
    await go('/default/index');
    await expectTextCI('Menu Ajuda do admin com Manual do usuário e Documentação técnica', 'Ajuda', 'Manual do usuário', 'Documentação técnica');
    for (const [route, title] of DOCS) {
        const st = await go(route);
        const s = await docShape();
        check(`admin abre ${route}: 200, título "${title}" e data do arquivo`, st === 200 && s.title.trim() === title &&
            /Última alteração do arquivo: \d{2}\/\d{2}\/\d{4}/.test(s.sub), `${st} | ${s.title} | ${s.sub}`);
        check(`${route}: barra com os 3 documentos e o atual marcado`, s.bar.length === 3 && s.current === title, `${s.bar.join(', ')} | atual: ${s.current}`);
        const an = await docAnchors();
        check(`${route}: sumário com entradas e nenhuma âncora quebrada`, an.toc > 0 && an.broken.length === 0,
            `${an.toc} no sumário, ${an.total} links internos` + (an.broken.length ? '; quebradas: ' + an.broken.slice(0, 5).join(', ') : ''));
        check(`${route}: texto fora de código sem ** solto (ênfase convertida)`, s.stars === 0, `${s.stars} ocorrência(s)`);
        const h = await docHtmlAudit(route);
        check(`${route}: HTML do documento só com marcas e atributos da lista fechada`, h.found && h.size > 0 && h.bad.length === 0,
            h.bad.length ? 'fora da lista: ' + h.bad.join(' ') : `${h.size} caracteres`);
        check(`${route}: links só internos (âncora ou /docs/)`, h.outside.length === 0, h.outside.slice(0, 5).join(' '));
        check(`${route}: sem script inline, style= nem evento inline`, !h.inline.script && !h.inline.style && !h.inline.event, JSON.stringify(h.inline));
        if (route === '/docs/manual') {
            check('Manual: capturas da homologação, todas pela rota /docs/image/ (CR-044)', h.imgs.length > 0 && h.imgOutside.length === 0,
                `${h.imgs.length} imagem(ns)` + (h.imgOutside.length ? '; fora da rota: ' + h.imgOutside.slice(0, 3).join(' ') : ''));
            manualImgs = Array.from(new Set(h.imgs));
            await snap('Manual do usuário na tela, com o sumário');
        } else {
            check(`${route}: sem imagem (só o manual tem, CR-044)`, h.imgs.length === 0, `${h.imgs.length} imagem(ns)`);
        }
        if (route === '/docs/readme') {
            check('README: tabelas e blocos de código convertidos', s.tables > 0 && s.pres > 0, `${s.tables} tabela(s), ${s.pres} bloco(s)`);
            await snap('README na tela (VIEW_TECH_DOCS)');
        }
        if (route === '/docs/agents') check('AGENTS: tabelas convertidas', s.tables > 0, `${s.tables} tabela(s)`);
    }
    // (2) Âncora pela URL: o manual abre no ponto do link
    await go('/docs/manual');
    const firstToc = await page.evaluate(() => { const a = document.querySelector('.sss-doc-toc a'); return a ? a.getAttribute('href') : ''; });
    if (firstToc) {
        await Promise.all([page.waitForFunction((h) => location.hash === h, {}, firstToc), page.click('.sss-doc-toc a')]);
        const ok = await page.evaluate((h) => !!document.getElementById(decodeURIComponent(h.slice(1))), firstToc);
        check('Clique no sumário do manual leva à seção', ok, firstToc);
        await snap('Manual: seção aberta pelo sumário');
    } else {
        check('Clique no sumário do manual leva à seção', false, 'sumário vazio');
    }
    // (3) Métodos, rota inexistente e cabeçalhos
    const head = await page.evaluate(async (u) => {
        const r = await fetch(u, { method: 'HEAD', credentials: 'same-origin' });
        return { status: r.status, cache: r.headers.get('cache-control') || '', type: r.headers.get('content-type') || '' };
    }, APP_PATH + '/docs/manual');
    check('HEAD /docs/manual: 200, text/html e Cache-Control no-store', head.status === 200 && head.type.includes('text/html') &&
        head.cache.includes('no-store'), JSON.stringify(head));
    const post = await browserPost('/docs/manual', 'valid', {});
    check('POST /docs/manual com CSRF válido: 405', post.status === 405, 'HTTP ' + post.status);
    const nf = await go('/docs/inexistente');
    check('Documento fora da lista (/docs/inexistente): 404', nf === 404, 'HTTP ' + nf);
    // (3b) Imagens do manual (CR-044): carregam na tela, respondem pela rota, com os cabeçalhos certos
    await go('/docs/manual');
    const shown = await page.evaluate(async () => {
        const img = document.querySelector('article.sss-doc img.sss-doc-img');
        if (!img) return { ok: false, detail: 'nenhuma img.sss-doc-img' };
        img.scrollIntoView();
        for (let i = 0; i < 50 && !(img.complete && img.naturalWidth > 0); i++) await new Promise((r) => setTimeout(r, 200));
        return { ok: img.complete && img.naturalWidth > 0, detail: `${img.getAttribute('src')} ${img.naturalWidth}x${img.naturalHeight}` };
    });
    check('Manual: a primeira captura carrega na tela (lazy, depois de rolar até ela)', shown.ok, shown.detail);
    const failHead = [];
    for (const src of manualImgs) {
        const r = await imageFetch(src, 'HEAD');
        if (r.status !== 200 || !r.type.startsWith('image/png')) failHead.push(`${src} → ${r.status} ${r.type}`);
    }
    check(`HEAD nas ${manualImgs.length} imagens citadas pelo manual: 200 e image/png`, manualImgs.length > 0 && failHead.length === 0,
        failHead.slice(0, 5).join('; '));
    const first = manualImgs[0] || APP_PATH + '/docs/image/inexistente.png';
    const g = await imageFetch(first, 'GET');
    check('GET da imagem: 200, image/png, nosniff, Content-Length e cache privado de 1 hora, sem anexo',
        g.status === 200 && g.type.startsWith('image/png') && g.nosniff === 'nosniff' && Number(g.length) === g.body && g.body > 0
        && g.cache.includes('private') && g.cache.includes('max-age=3600') && !g.cache.includes('no-store') && !g.disposition,
        JSON.stringify(g));
    const failName = [];
    for (const bad of ['inexistente.png', 'CT-01_1.jpg', '..%2FMANUAL_DO_USUARIO.md', '.oculta.png', '']) {
        const r = await imageFetch(APP_PATH + '/docs/image/' + bad, 'GET');
        if (r.status !== 404) failName.push(`'${bad}' → ${r.status}`);
    }
    check('Imagem com nome inválido, ausente ou fora da pasta: 404', failName.length === 0, failName.join('; '));
    const imgPost = await browserPost(first.slice(APP_PATH.length), 'valid', {});
    check('POST na imagem com CSRF válido: 405', imgPost.status === 405, 'HTTP ' + imgPost.status);
    const anon = await nodeGet(first.slice(APP_PATH.length), false);
    check('Imagem sem sessão: redireciona para o login, sem servir o arquivo', anon.status === 303 && anon.location.includes('/default/login'),
        `${anon.status} → ${anon.location}`);
    // (4) Perfis sem VIEW_TECH_DOCS: o manual abre, sem barra; README e AGENTS dão 403
    for (const user of ['op.prod', 'consulta', USR_RESTRITO]) {
        await login(user);
        await go('/default/index');
        await expectTextCI(`${user}: menu Ajuda com Manual do usuário`, 'Ajuda', 'Manual do usuário');
        await expectNoTextCI(`${user}: sem o item Documentação técnica`, 'Documentação técnica');
        const st = await go('/docs/manual');
        const s = await docShape();
        check(`${user} abre o manual (200), sem a barra de troca`, st === 200 && s.title.trim() === 'Manual do usuário' && s.bar.length === 0,
            `${st} | barra: ${s.bar.length}`);
        const r = await go('/docs/readme');
        const r403 = await has('Você não tem permissão');
        const a = await go('/docs/agents');
        check(`${user} sem VIEW_TECH_DOCS: 403 no README e no AGENTS`, r === 403 && r403 && a === 403, `README ${r} / AGENTS ${a}`);
        const ui = await imageFetch(first, 'HEAD');
        check(`${user}: imagem do manual responde (200, mesma regra de acesso do manual)`, ui.status === 200, 'HTTP ' + ui.status);
    }
    await login('consulta');
    await go('/docs/readme');
    await snap('README: 403 para o perfil CONSULTA');
    note('Os documentos são lidos do disco a cada pedido, com cache invalidado quando o arquivo muda (data, tamanho e inode): '
        + 'uma atualização do arquivo aparece sem reiniciar o web. A leitura não é auditada, como as demais consultas.');
};

// CT-41 (CR-042, fase G7; D-G9): grupos de execução de ponta a ponta, com o avanço pelo ciclo do orquestrador
// do agente (G6). Dois scripts de diagnóstico próprios (diag_grupo_ok, que grava a saída, e diag_grupo_falha, com
// arquivo ausente: PRECHECK_FAILED, e diag_grupo_espera, que fica rodando) e dois grupos com o carimbo da rodada,
// em GFPREPROD:
//   A: ok (Parar) -> falha (Continuar) -> ok (Parar): os três passos rodam e a execução termina com erro; a
//      retomada refaz do passo 2 em diante, com o ticket novo ligado ao anterior (Reexecuções, D-G10);
//   B: espera (Continuar) -> ok (Parar): com o passo 1 rodando, Cancelar execução sinaliza o agente, que encerra o
//      processo; o avanço termina a execução como cancelada, mesmo com Continuar, e o passo 2 não roda.
// O caso confere ainda a trilha (GROUP_RUN_*), a linha do grupo no detalhe do ticket e a lista para quem só
// consulta. Ao final, os grupos e os scripts de diagnóstico ficam desativados.
const GRP_WAIT_S = parseInt(process.env.SSS_HOM_GROUP_WAIT_S || '300', 10);

async function runShape(rid) {
    const st = await go(`/exec_groups/view/${rid}`);
    const shape = await page.evaluate(() => {
        const badge = document.querySelector('.sss-page-title .sss-status span');
        const rows = Array.from(document.querySelectorAll('section[aria-labelledby="title-run-steps"] tbody tr'));
        return {
            status: badge ? badge.textContent.trim() : '',
            steps: rows.map((r) => {
                const td = r.querySelectorAll('td');
                const a = r.querySelector('a[href*="/tickets/detail/"]');
                return { label: td[4] ? td[4].innerText.trim() : '',
                    ticket: a ? parseInt(a.getAttribute('href').match(/detail\/(\d+)/)[1], 10) : null };
            }),
        };
    });
    shape.http = st;
    return shape;
}

async function waitRun(rid, labels, timeoutS) {
    const end = Date.now() + timeoutS * 1000;
    let s = await runShape(rid);
    while (!labels.includes(s.status) && Date.now() < end) {
        await sleep(5000);
        s = await runShape(rid);
    }
    return s;
}

const stepsText = (s) => s.steps.map((x, i) => `${i + 1}:${x.label}${x.ticket ? '#' + x.ticket : ''}`).join(' ');

// Cria (ou reaproveita, na mesma rodada) o grupo com os passos [script, ambiente, regra de falha].
async function groupWithSteps(name, steps) {
    await go(`/admin_exec_groups/index?name=${encodeURIComponent(name)}`);
    let gid = await page.$$eval('table tbody tr a', (as, n) => {
        const a = as.find((x) => x.innerText.trim() === n && /\/admin_exec_groups\/form\/\d+/.test(x.getAttribute('href')));
        return a ? parseInt(a.getAttribute('href').match(/form\/(\d+)/)[1], 10) : null;
    }, name);
    if (gid) return { gid, created: false };
    await go('/admin_exec_groups/form');
    await fill('#field-name', name);
    await fill('#field-description', 'Grupo da homologacao do CR-042 (CT-41)');
    await submit('/admin_exec_groups/save');
    const m = page.url().match(/\/admin_exec_groups\/form\/(\d+)/);
    gid = m ? parseInt(m[1], 10) : null;
    for (const [sid, env, rule] of steps) {
        if (!gid) break;
        await go(`/admin_exec_groups/step_form/${gid}?script_id=${sid}&environment=${env}`);
        await fill('#field-on_failure', rule);
        await submit('/admin_exec_groups/save_step');
    }
    return { gid, created: true };
}

async function dispatchGroup(gid) {
    await go(`/exec_groups/run/${gid}`);
    await fill('#field-priority', '2');
    await submit('/exec_groups/run');
    const m = page.url().match(/\/exec_groups\/view\/(\d+)/);
    return m ? parseInt(m[1], 10) : null;
}

CTS['CT-41'] = async () => {
    begin('CT-41', 'Grupos de execução (CR-042): disparo, avanço pelo agente, falha com Continuar, retomada e cancelamento');
    const ok = await diagScript('diag_grupo_ok', path.join(DIAG, 'gerar_saida.sh'),
        'Diagnostico do CR-042: passo que da certo (grava a saida)');
    const bad = await diagScript('diag_grupo_falha', path.join(DIAG, 'gerar_saida.sh'),
        'Diagnostico do CR-042: passo que falha (arquivo ausente)');
    await go(`/admin_scripts/form/${bad}`);
    await fill('#field-path_file', path.join(DIAG, 'nao_existe_grupo.sh'));
    await submit('/admin_scripts/save');
    const wait = await diagScript('diag_grupo_espera', path.join(DIAG, 'esperar.sh'),
        'Diagnostico do CR-042: passo que fica rodando ate ser cancelado');
    state.ct41 = { ok, bad, wait };
    saveState();

    // (1) Cadastro pela tela: grupo A com três passos e a regra de falha de cada um
    const nameA = `${STAMP}_GRUPO_A`;
    const a = await groupWithSteps(nameA, [[ok, 'GFPREPROD', 'STOP'], [bad, 'GFPREPROD', 'CONTINUE'], [ok, 'GFPREPROD', 'STOP']]);
    await go(`/admin_exec_groups/form/${a.gid}`);
    await expectText(`Grupo ${nameA} com os três passos na ordem e a regra de falha`, 'diag_grupo_ok', 'diag_grupo_falha', 'Continuar', 'Parar');
    await snap('Cadastro do grupo A com três passos', { full: true });

    // (2) Disparo e avanço: o agente cria o ticket de cada passo quando o anterior termina
    await go('/exec_groups/index');
    await expectText('Operação > Execuções de Grupos lista o grupo para disparar', nameA);
    const ra = await dispatchGroup(a.gid);
    check(`Disparo do grupo A criou a execução #${ra}`, !!ra, page.url().replace(BASE_URL, ''));
    // Passo na fila mostra o estado do ticket (Esperando ou Rodando, CR-042 §4).
    const first = await text();
    check('Detalhe da execução logo após o disparo: passo 1 com ticket esperando ou rodando',
        first.includes('Passo 1 de 3') && (first.includes('Esperando') || first.includes('Rodando')));
    await snap('Execução do grupo A logo após o disparo', { full: true });
    const s1 = await waitRun(ra, ['Deu erro', 'Deu certo', 'Cancelado'], GRP_WAIT_S);
    check('Grupo A: os três passos rodaram (o passo 2 falhou com Continuar) e a execução terminou com erro',
        s1.status === 'Deu erro' && s1.steps.length === 3 && s1.steps[0].label === 'Deu certo' &&
        s1.steps[1].label === 'Deu erro' && s1.steps[2].label === 'Deu certo' && s1.steps.every((x) => x.ticket),
        `${s1.status} | ${stepsText(s1)}`);
    await snap('Grupo A terminado: passo 2 com erro, passo 3 rodou por causa do Continuar', { full: true });
    const t2 = s1.steps[1].ticket;
    if (s1.steps[1].ticket) {
        await go(`/tickets/detail/${s1.steps[1].ticket}`);
        await expectText('Detalhe do ticket do passo 2: linha do grupo e falha na conferência do arquivo',
            'Grupo de execução', `Passo 2 de 3 do grupo ${nameA}`, `execução #${ra}`, 'PRECHECK_FAILED');
        await snap('Ticket do passo 2 com a linha do grupo de execução', { full: true });
    }
    if (s1.steps[2].ticket) {
        await go(`/tickets/detail/${s1.steps[2].ticket}`);
        await expectText('Ticket do passo 3 criado pelo agente (SYSTEM:<agente>), com o solicitante da execução',
            `Passo 3 de 3 do grupo ${nameA}`, 'admin');
    }

    // (3) Retomada: refaz do primeiro passo sem sucesso (2) em diante, com o ticket novo ligado ao anterior
    await go(`/exec_groups/view/${ra}`);
    const canResume = await clickText('button', 'Retomar');
    if (canResume) await confirmModal();
    await expectText('Retomada aceita: execução de novo em andamento a partir do passo 2', 'Passo 2 de 3');
    const s2 = await waitRun(ra, ['Deu erro', 'Deu certo', 'Cancelado'], GRP_WAIT_S);
    check('Grupo A retomado: passo 1 mantido, passos 2 e 3 rodaram de novo com tickets novos, fim com erro',
        canResume && s2.status === 'Deu erro' && s2.steps[0].ticket === s1.steps[0].ticket &&
        s2.steps[1].ticket && s2.steps[1].ticket !== t2 && s2.steps[2].ticket && s2.steps[2].ticket !== s1.steps[2].ticket,
        `${s2.status} | ${stepsText(s2)}`);
    if (s2.steps[1].ticket) {
        await go(`/tickets/detail/${s2.steps[1].ticket}`);
        await expectText('Ticket refeito do passo 2 aponta o anterior em Reexecuções (TICKET_RERUN)', `#${t2}`);
    }
    if (s2.steps[2].ticket) {
        await go(`/tickets/detail/${s2.steps[2].ticket}`);
        await expectText('Ticket refeito do passo 3 (criado pelo agente) aponta o anterior (D-G10)', `#${s1.steps[2].ticket}`);
        await snap('Passo 3 refeito com o ticket anterior em Reexecuções', { full: true });
    }

    // (4) Cancelamento: grupo B com o passo 1 rodando; o agente encerra o processo e o avanço, a execução
    const nameB = `${STAMP}_GRUPO_B`;
    const b = await groupWithSteps(nameB, [[wait, 'GFPREPROD', 'CONTINUE'], [ok, 'GFPREPROD', 'STOP']]);
    const rb = await dispatchGroup(b.gid);
    check(`Disparo do grupo B criou a execução #${rb}`, !!rb, page.url().replace(BASE_URL, ''));
    const sb = rb ? await runShape(rb) : { steps: [] };
    const tb = sb.steps.length ? sb.steps[0].ticket : null;
    const running = tb ? await waitStatus(tb, ['Rodando', 'Deu certo', 'Deu erro', 'Cancelado'], 120) : '';
    check(`Passo 1 do grupo B (ticket #${tb}) rodando antes do cancelamento`, running === 'Rodando', running);
    await go(`/exec_groups/view/${rb}`);
    const cancel = await clickText('button', 'Cancelar execução');
    if (cancel) await confirmModal();
    await expectText('Cancelamento do passo em andamento: pedido ao agente; a execução termina como cancelada em seguida',
        'Cancelamento pedido ao agente');
    const s3 = await waitRun(rb, ['Cancelado', 'Deu erro', 'Deu certo'], 180);
    check('Grupo B cancelado pelo avanço (passo 1 com Continuar): passo 2 não rodou',
        cancel && s3.status === 'Cancelado' && s3.steps[0].label === 'Cancelado' && s3.steps[1].label === 'Não rodou',
        `${s3.status} | ${stepsText(s3)}`);
    await snap('Grupo B cancelado: o passo seguinte não rodou', { full: true });

    // (5) Trilha: disparo, cancelamento, retomada e encerramento pelo agente
    for (const [action, who] of [['GROUP_RUN_CREATE', 'admin'], ['GROUP_RUN_CANCEL', 'admin'],
        ['GROUP_RUN_RESUME', 'admin'], ['GROUP_RUN_FINISH', 'SYSTEM:']]) {
        await go(`/audit/index?action=${action}`);
        await expectText(`Auditoria ${action} com o ator ${who}`, action, who, 'execucao #');
    }
    await go('/audit/index?action=GROUP_RUN_FINISH');
    // Detalhe longo fica recolhido ("ver mais"): confere o texto completo da linha, não só o visível.
    const finish = await page.$eval('table tbody', (t) => t.textContent.replace(/\s+/g, ' '));
    const wanted = [`${nameA} execucao #${ra}: passo 3 de 3 SUCCESS -> FAILED`,
        `${nameB} execucao #${rb}: passo 1 de 2 CANCELLED -> CANCELLED`];
    check('GROUP_RUN_FINISH dos dois grupos com o resultado', wanted.every((w) => finish.includes(w)),
        wanted.filter((w) => !finish.includes(w)).join(' | '));
    await snap('Auditoria do encerramento pelo agente (GROUP_RUN_FINISH)', { full: true });

    // (6) Quem só consulta vê as execuções, sem disparar, cancelar nem retomar
    await login('consulta');
    const li = await go('/exec_groups/index');
    check('consulta (VIEW_LOGS) abre a lista de execuções', li === 200 && await has(nameA), 'HTTP ' + li);
    const vw = await go(`/exec_groups/view/${ra}`);
    check('consulta vê o detalhe sem os botões Retomar e Cancelar execução',
        vw === 200 && !(await has('Retomar')) && !(await has('Cancelar execução')), 'HTTP ' + vw);
    const rn = await go(`/exec_groups/run/${a.gid}`);
    check('consulta sem EXEC_SCRIPT: 403 no disparo', rn === 403, 'HTTP ' + rn);

    // (7) Limpeza: grupos e scripts de diagnóstico desativados (ficam como evidência)
    await login('admin');
    for (const g of [a.gid, b.gid]) {
        await go(`/admin_exec_groups/form/${g}`);
        if (await clickText('button', 'Desativar')) await confirmModal();
        await go(`/admin_exec_groups/form/${g}`);
        check(`Grupo #${g} desativado ao final`, await hasButton('Reativar'));
    }
    check('Scripts de diagnóstico do grupo desativados ao final',
        await deactivateScript(ok) && await deactivateScript(bad) && await deactivateScript(wait));
    note('Atraso esperado entre um passo e o seguinte: até um ciclo do orquestrador (orchestrator_interval_s, 10 s no padrão), '
        + 'mais o claim. Qualquer agente avança qualquer execução (D-G2); o avanço está nos testes automatizados de ponta a ponta.');
};

// CT-42 (H3 da homologação minuciosa): cadastros. Credenciais de ambiente (a senha é cifrada, nunca volta à tela,
// à auditoria nem ao HTML), conflito de versão com dois editores (duas abas da mesma sessão) em cada cadastro com
// versão, validações e limites de cada cadastro (nada é gravado), desativar e reativar parâmetro e listas com
// página e tamanho saneados. Massa própria com o carimbo da rodada (ambiente, parâmetro, script de diagnóstico e
// grupo), desativada no fim. O "toggle" e o "delete" negados nos Parâmetros Compartilhados estão no CT-37.
const CONFLICT_MSG = 'Outra pessoa mudou este registro enquanto você editava.';

// Dois editores: a aba B grava primeiro; a aba A, com a versão antiga, recebe o conflito e nada dela é gravado.
async function twoEditors(label, formPath, action, selector, valueB, valueA) {
    const p2 = await browser.newPage();
    let savedB = '';
    try {
        await go(formPath);
        await p2.goto(BASE_URL + formPath, { waitUntil: 'networkidle0' });
        await p2.$eval(selector, (e, v) => { e.value = v; }, valueB);
        const form2 = await p2.$(`form[action$="${action}"]`);
        if (form2) await form2.evaluate((f) => { f.noValidate = true; });
        const btn2 = form2 && await form2.$('button[type="submit"]:not([formaction])');
        if (btn2) await Promise.all([p2.waitForNavigation({ waitUntil: 'networkidle0' }), btn2.click()]);
        savedB = await p2.evaluate(() => document.body.innerText);
    } finally {
        await p2.close();
    }
    await fill(selector, valueA);
    const form = await page.$(`form[action$="${action}"]`);
    // Desliga a validação do navegador (pattern, required, maxlength): quem valida aqui é o servidor.
    if (form) await form.evaluate((f) => { f.noValidate = true; });
    const btn = form && await form.$('button[type="submit"]:not([formaction])');
    if (btn) await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }), btn.click()]);
    const conflict = await has(CONFLICT_MSG);
    if (conflict && label.startsWith('Usuário')) await snap('Conflito de versão: o segundo editor recebe o aviso e nada é gravado', { full: true });
    await go(formPath);
    const kept = await page.$eval(selector, (e) => e.value);
    check(`${label}: dois editores, o segundo recebe "${CONFLICT_MSG}" e fica a gravação do primeiro`,
        !savedB.includes(CONFLICT_MSG) && conflict && kept === valueB, `aviso=${conflict} | valor atual: ${kept}`);
}

// Formulário novo com valores inválidos: a mensagem (ou uma das mensagens, se vier uma lista) aparece e nenhum
// registro com o nome é criado.
async function rejectNew(label, formPath, action, values, message, list) {
    await go(formPath);
    for (const [sel, val] of values) await fill(sel, val);
    const form = await page.$(`form[action$="${action}"]`);
    // Desliga a validação do navegador (pattern, required, maxlength): quem valida aqui é o servidor.
    if (form) await form.evaluate((f) => { f.noValidate = true; });
    const btn = form && await form.$('button[type="submit"]:not([formaction])');
    if (btn) await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }), btn.click()]);
    const messages = Array.isArray(message) ? message : [message];
    const pageText = await text();
    const shown = messages.some((m) => pageText.includes(m));
    let created = null;
    if (list) created = await idFromList(list[0], list[1], list[2]);
    let shownErrors = '';
    if (!shown) {
        shownErrors = (await page.$$eval('.invalid-feedback, .alert, [role="alert"]', (els) => els
            .map((e) => e.innerText.trim()).filter((t) => t))).join(' | ').slice(0, 300);
    }
    check(`${label}: recusado com "${messages.join('" ou "')}"${list ? ' e nada gravado' : ''}`, shown && !created,
        created ? `gravou #${created}` : shownErrors);
}

CTS['CT-42'] = async () => {
    begin('CT-42', 'Cadastros (H3): credenciais de ambiente, conflito de versão, validações, limites e listas saneadas');
    await login('admin');
    const envName = `${STAMP}_ENV`;
    const pcode = `${STAMP.toLowerCase()}_ct42`;
    const envPass = 'Hml#' + require('crypto').randomBytes(12).toString('hex');
    const envPass2 = 'Hml#' + require('crypto').randomBytes(12).toString('hex');
    const listEnv = [`/admin_environments/index?name=${envName}`, envName, '/admin_environments/form/'];

    // (1) Ambiente: validações e limites (nada gravado)
    const envNew = '/admin_environments/form';
    await rejectNew('Ambiente com nome em minúsculas', envNew, '/admin_environments/save',
        [['#field-name', envName.toLowerCase()], ['#field-connection', 'db01.local:1521/svc']],
        'Use de 1 a 30 caracteres: letras maiúsculas, dígitos e _', [`/admin_environments/index?name=${envName.toLowerCase()}`, envName.toLowerCase(), '/admin_environments/form/']);
    await rejectNew('Ambiente INTERNAL', envNew, '/admin_environments/save', [['#field-name', 'INTERNAL'], ['#field-connection', 'db01.local:1521/svc']],
        'O nome INTERNAL é reservado', null);
    await rejectNew('Ambiente com nome repetido (GFPREPROD)', envNew, '/admin_environments/save',
        [['#field-name', 'GFPREPROD'], ['#field-connection', 'db01.local:1521/svc']], 'Já existe um ambiente com este nome.', null);
    await rejectNew('DSN com usuário e senha', envNew, '/admin_environments/save',
        [['#field-name', envName], ['#field-connection', 'usr/' + envPass + '@db01.local:1521/svc']], 'Informe apenas o DSN, sem usuário e senha.', listEnv);
    check('A senha digitada no DSN recusado não volta na página', !(await page.content()).includes(envPass));
    await rejectNew('DSN acima de 250 caracteres', envNew, '/admin_environments/save',
        [['#field-name', envName], ['#field-connection', 'db01.local:1521/' + 's'.repeat(240)]], 'O DSN deve ter no máximo 250 caracteres.', listEnv);
    await rejectNew('Usuário do ambiente sem senha', envNew, '/admin_environments/save',
        [['#field-name', envName], ['#field-connection', 'db01.local:1521/svc'], ['#field-environment_user', 'app_homolog']],
        'Informe uma senha com pelo menos 4 caracteres para salvar o usuário.', listEnv);
    await rejectNew('Senha do ambiente com 3 caracteres', envNew, '/admin_environments/save',
        [['#field-name', envName], ['#field-connection', 'db01.local:1521/svc'], ['#field-environment_user', 'app_homolog'],
            ['#field-environment_password', 'abc']], 'A senha do ambiente deve ter de 4 a', listEnv);

    // (2) Ambiente com credencial: a senha é cifrada e nunca reaparece
    let eid = await idFromList(...listEnv);
    if (!eid) {
        await go(envNew);
        await fill('#field-name', envName);
        await fill('#field-description', 'Ambiente da homologacao do CT-42 (sem agente)');
        await fill('#field-connection', 'db01.local:1521/svc');
        await fill('#field-environment_user', 'app_homolog');
        await fill('#field-environment_password', envPass);
        await submit('/admin_environments/save');
        eid = await idFromList(...listEnv);
    } else {
        await go(`/admin_environments/form/${eid}`);
        if (await hasButton('Reativar')) { await clickText('button', 'Reativar'); await confirmModal(); }
        await go(`/admin_environments/form/${eid}`);
        await fill('#field-environment_user', 'app_homolog');
        await fill('#field-environment_password', envPass);
        await submit('/admin_environments/save');
    }
    check(`Ambiente ${envName} gravado com usuário e senha`, !!eid, eid ? '#' + eid : 'não encontrado');
    await go('/admin_environments/index');
    await expectText('Lista de ambientes explica que a senha fica cifrada no cadastro', 'com a senha cifrada, que nunca reaparece na tela');
    await go(`/admin_environments/form/${eid}`);
    let html = await page.content();
    const pwdValue = await page.$eval('#field-environment_password', (e) => e.value);
    check('Formulário do ambiente: usuário de volta, campo de senha vazio, senha e enc1: fora do HTML',
        (await page.$eval('#field-environment_user', (e) => e.value)) === 'app_homolog' && pwdValue === '' &&
        !html.includes(envPass) && !/enc1:/.test(html), `senha no campo: ${pwdValue ? 'preenchida' : 'vazia'}`);
    check('Opção "Remover credencial do cadastro" presente com credencial gravada', !!(await page.$('#field-remove_environment_credential')));
    await snap('Ambiente com credencial: a senha não reaparece e há a opção de remover', { full: true });
    await fill('#field-description', 'Ambiente da homologacao do CT-42 (senha mantida)');
    await submit('/admin_environments/save');
    await go(`/admin_environments/form/${eid}`);
    check('Gravar com a senha vazia mantém a credencial', !!(await page.$('#field-remove_environment_credential')));
    await fill('#field-environment_user', 'app_homolog2');
    await submit('/admin_environments/save');
    await expectText('Trocar o usuário sem informar a senha: recusado', 'Ao trocar o usuário, informe a senha do novo usuário.');
    await go(`/admin_environments/form/${eid}`);
    await fill('#field-environment_user', 'app_homolog2');
    await fill('#field-environment_password', envPass2);
    await submit('/admin_environments/save');
    await go(`/admin_environments/form/${eid}`);
    check('Usuário trocado com a senha nova', (await page.$eval('#field-environment_user', (e) => e.value)) === 'app_homolog2');
    await page.$eval('#field-remove_environment_credential', (e) => { e.checked = true; });
    await fill('#field-environment_password', envPass2);
    await submit('/admin_environments/save');
    await expectText('Remover a credencial com senha preenchida: recusado', 'Para remover a credencial, deixe a senha vazia e use a opção de remoção.');
    await go(`/admin_environments/form/${eid}`);
    await page.$eval('#field-remove_environment_credential', (e) => { e.checked = true; });
    await submit('/admin_environments/save');
    await go(`/admin_environments/form/${eid}`);
    check('Credencial removida: usuário vazio e sem a opção de remover',
        (await page.$eval('#field-environment_user', (e) => e.value)) === '' && !(await page.$('#field-remove_environment_credential')));
    await go(`/audit/index?entity=tbsss_environments&entity_id=${eid}`);
    const trail = await page.$eval('table tbody', (t) => t.textContent);
    check('Trilha do ambiente com as gravações, sem a senha nem enc1:', trail.includes(envName) &&
        !trail.includes(envPass) && !trail.includes(envPass2) && !/enc1:/.test(trail));
    await snap('Trilha do ambiente sem senha nem token', { full: true });

    // (3) Usuários, perfis, parâmetros e scripts: validações e limites
    await rejectNew('Login com espaço e maiúsculas', '/admin_users/form', '/admin_users/save',
        [['#field-login', 'Maria Silva'], ['#field-name', 'Teste'], ['#field-password', SEED_PASS], ['#field-confirmation', SEED_PASS]],
        'Use de 3 a 30 caracteres: letras minúsculas', null);
    const prfId = (state.restrito && state.restrito.profile) || await idFromList(`/admin_profiles/index?name=${PRF_RESTRITO}`, PRF_RESTRITO, '/admin_profiles/form/');
    await rejectNew('Login repetido (admin)', '/admin_users/form', '/admin_users/save',
        [['#field-login', 'admin'], ['#field-name', 'Outro admin'], ['#field-profile_id', String(prfId)], ['#field-password', SEED_PASS],
            ['#field-confirmation', SEED_PASS]], 'Já existe um usuário com este login.', null);
    await rejectNew('Nome do usuário acima de 60 caracteres', '/admin_users/form', '/admin_users/save',
        [['#field-login', 'homolog.ct42'], ['#field-name', 'N'.repeat(61)], ['#field-profile_id', String(prfId)], ['#field-password', SEED_PASS],
            ['#field-confirmation', SEED_PASS]], 'O nome deve ter no máximo 60 caracteres.',
        ['/admin_users/index?login=homolog.ct42', 'homolog.ct42', '/admin_users/form/']);
    await rejectNew('Confirmação diferente da senha', '/admin_users/form', '/admin_users/save',
        [['#field-login', 'homolog.ct42'], ['#field-name', 'Teste'], ['#field-profile_id', String(prfId)], ['#field-password', SEED_PASS],
            ['#field-confirmation', SEED_PASS + 'x']], 'A confirmação não confere com a nova senha.',
        ['/admin_users/index?login=homolog.ct42', 'homolog.ct42', '/admin_users/form/']);
    await rejectNew('Perfil com minúsculas', '/admin_profiles/form', '/admin_profiles/save', [['#field-name', 'homolog ct42']],
        'Use de 1 a 30 caracteres: letras maiúsculas, dígitos e _', null);
    await rejectNew('Perfil repetido (OPERADOR)', '/admin_profiles/form', '/admin_profiles/save', [['#field-name', 'OPERADOR']],
        'Já existe um perfil com este nome.', null);
    await rejectNew('Descrição do perfil acima de 100 caracteres', '/admin_profiles/form', '/admin_profiles/save',
        [['#field-name', `${STAMP}_P42`], ['#field-description', 'd'.repeat(101)]], 'A descrição deve ter no máximo 100 caracteres.',
        [`/admin_profiles/index?name=${STAMP}_P42`, `${STAMP}_P42`, '/admin_profiles/form/']);
    await rejectNew('Código de parâmetro com espaço e maiúsculas', '/admin_parameters/form', '/admin_parameters/save',
        [['#field-code', 'Data Ref'], ['#field-label', 'Teste'], ['#field-component_type', 'TEXT']],
        'Use de 1 a 100 caracteres: letras minúsculas, dígitos e _', null);
    await rejectNew('Parâmetro sem rótulo', '/admin_parameters/form', '/admin_parameters/save',
        [['#field-code', pcode], ['#field-label', ''], ['#field-component_type', 'TEXT']], 'Informe o rótulo exibido ao usuário.',
        [`/admin_parameters/index?code=${pcode}`, pcode, '/admin_parameters/form/']);
    let pid = await idFromList(`/admin_parameters/index?code=${pcode}`, pcode, '/admin_parameters/form/');
    if (!pid) {
        await go('/admin_parameters/form');
        await fill('#field-code', pcode);
        await fill('#field-label', 'Cadastro CT-42');
        await fill('#field-component_type', 'TEXT');
        await submit('/admin_parameters/save');
        pid = await idFromList(`/admin_parameters/index?code=${pcode}`, pcode, '/admin_parameters/form/');
    }
    await rejectNew('Código de parâmetro repetido', '/admin_parameters/form', '/admin_parameters/save',
        [['#field-code', pcode], ['#field-label', 'Outro'], ['#field-component_type', 'TEXT']], 'Já existe um parâmetro com este código.', null);
    await rejectNew('Rótulo do parâmetro acima de 60 caracteres', '/admin_parameters/form', '/admin_parameters/save',
        [['#field-code', pcode + '_x'], ['#field-label', 'r'.repeat(61)], ['#field-component_type', 'TEXT']], 'O rótulo deve ter no máximo 60 caracteres.',
        [`/admin_parameters/index?code=${pcode}_x`, pcode + '_x', '/admin_parameters/form/']);
    const sid = await diagScript('diag_ct42', path.join(DIAG, 'gerar_saida.sh'), 'Diagnostico do CT-42 (cadastros)');
    await rejectNew('Script com nome repetido', '/admin_scripts/form', '/admin_scripts/save',
        [['#field-name', 'diag_ct42'], ['#field-interpreter', 'sh'], ['#field-path_file', path.join(DIAG, 'gerar_saida.sh')],
            ['#field-script_group', 'HOMOLOGACAO'], ['#field-category', 'DIAGNOSTICO'], ['#field-stage', 'EXECUCAO']],
        // O diretório automático de Upload do script tem o mesmo nome e é conferido antes da chave única do banco.
        ['Já existe um script com este nome.', 'Já existe um diretório de Upload cadastrado com o mesmo nome do script'], null);
    await rejectNew('Script sem grupo', '/admin_scripts/form', '/admin_scripts/save',
        [['#field-name', 'diag_ct42_sem_grupo'], ['#field-interpreter', 'sh'], ['#field-path_file', path.join(DIAG, 'gerar_saida.sh')],
            ['#field-script_group', ''], ['#field-category', 'DIAGNOSTICO'], ['#field-stage', 'EXECUCAO']],
        'Informe o grupo do script.', ['/admin_scripts/index?name=diag_ct42_sem_grupo', 'diag_ct42_sem_grupo', '/admin_scripts/form/']);
    await snap('Validação no cadastro de scripts: nada é gravado', { full: true });

    // (4) Parâmetro: desativar e reativar pela tela
    await go(`/admin_parameters/form/${pid}`);
    if (await clickText('button', 'Desativar')) await confirmModal();
    await go(`/admin_parameters/form/${pid}`);
    const off = await hasButton('Reativar');
    if (off) { await clickText('button', 'Reativar'); await confirmModal(); }
    await go(`/admin_parameters/form/${pid}`);
    check('Parâmetro desativado e reativado pela tela', off && await hasButton('Desativar'));

    // (5) Conflito de versão com dois editores, em cada cadastro com versão
    const usr = (state.restrito && state.restrito.user) || await idFromList(`/admin_users/index?login=${USR_RESTRITO}`, USR_RESTRITO, '/admin_users/form/');
    const gres = await groupWithSteps(`${STAMP}_GRUPO_C42`, [[sid, 'GFPREPROD', 'STOP']]);
    const editors = [
        ['Usuário homolog.restrito', `/admin_users/form/${usr}`, '/admin_users/save', '#field-name'],
        [`Perfil ${PRF_RESTRITO}`, `/admin_profiles/form/${prfId}`, '/admin_profiles/save', '#field-description'],
        [`Ambiente ${envName}`, `/admin_environments/form/${eid}`, '/admin_environments/save', '#field-description'],
        [`Parâmetro ${pcode}`, `/admin_parameters/form/${pid}`, '/admin_parameters/save', '#field-label'],
        ['Script diag_ct42', `/admin_scripts/form/${sid}`, '/admin_scripts/save', '#field-description'],
        [`Grupo ${STAMP}_GRUPO_C42`, `/admin_exec_groups/form/${gres.gid}`, '/admin_exec_groups/save', '#field-description'],
    ];
    for (const [label, formPath, action, sel] of editors) {
        await go(formPath);
        const original = await page.$eval(sel, (e) => e.value).catch(() => null);
        if (original === null) { check(`${label}: formulário com o campo ${sel}`, false, formPath); continue; }
        await twoEditors(label, formPath, action, sel, `${original.slice(0, 40)} (aba B)`, `${original.slice(0, 40)} (aba A)`);
        await go(formPath);
        await fill(sel, original);
        await submit(action);
    }
    note('Agentes por Ambiente e Configurações também gravam com versão; ficam fora deste caso porque mudar o vínculo '
        + 'ou um parâmetro do agente afeta os agentes no ar (cobertos pelos testes automatizados e pelos CT-36 e CT-39).');

    // (6) Listas com página e tamanho saneados (fora do padrão vira página 1 e 20 por página)
    const lists = ['/admin_users/index', '/admin_profiles/index', '/admin_environments/index', '/admin_scripts/index',
        '/admin_parameters/index', '/admin_param_records/index', '/admin_upload_dirs/index', '/admin_agent_envs/index',
        '/admin_exec_groups/index', '/schedules/index', '/tickets/index', '/exec_groups/index', '/audit/index'];
    const bad = [];
    for (const l of lists) {
        for (const q of ['?page=0&size=9999', '?page=abc&size=-5', '?page=999999&size=20']) {
            const st = await go(l + q);
            const t = await text();
            if (st !== 200 || /Erro interno|Traceback|Internal Server Error/.test(t)) bad.push(`${l}${q} -> ${st}`);
            if (q.startsWith('?page=0') && /Página 0\b|Página -/.test(t)) bad.push(`${l}${q} -> página fora da faixa exibida`);
        }
    }
    check(`${lists.length} listas com page=0, page=abc, size=9999, size=-5 e page=999999: 200, sem erro`, bad.length === 0, bad.join(' | '));
    // A auditoria tem bem mais de 20 linhas: size=9999 tem de mostrar exatamente a página padrão de 20.
    await go('/audit/index?page=0&size=9999');
    const sizeShown = await page.$$eval('table tbody tr', (r) => r.length);
    check('Auditoria com page=0 e size=9999: página 1 com as 20 linhas do tamanho padrão', sizeShown === 20 &&
        await has('Página 1'), `${sizeShown} linha(s)`);
    await snap('Lista com página e tamanho fora do padrão: página 1, 20 por página', { full: true });

    // (7) Limpeza: massa própria desativada (fica como evidência)
    for (const [formPath, label] of [[`/admin_environments/form/${eid}`, `Ambiente ${envName}`], [`/admin_parameters/form/${pid}`, `Parâmetro ${pcode}`],
        [`/admin_exec_groups/form/${gres.gid}`, `Grupo ${STAMP}_GRUPO_C42`]]) {
        await go(formPath);
        if (await hasButton('Desativar')) { await clickText('button', 'Desativar'); await confirmModal(); }
        await go(formPath);
        check(`${label} desativado ao final`, await hasButton('Reativar'));
    }
    check('Script diag_ct42 desativado ao final', await deactivateScript(sid));
    // Rodada anterior interrompida: o ambiente de teste dela também é desativado (o vínculo de agente nunca existe)
    await go('/admin_environments/index?size=100');
    const leftovers = await page.$$eval('table tbody tr', (trs) => trs.map((tr) => {
        const a = Array.from(tr.querySelectorAll('a')).find((x) => /\/admin_environments\/form\/\d+/.test(x.getAttribute('href')));
        const named = Array.from(tr.querySelectorAll('td')).some((td) => /^HOMOLOG_\d+R\d+_ENV$/.test(td.innerText.trim()));
        return a && named ? parseInt(a.getAttribute('href').match(/form\/(\d+)/)[1], 10) : null;
    }).filter((x) => x));
    for (const old of leftovers) {
        await go(`/admin_environments/form/${old}`);
        if (await hasButton('Desativar')) {
            await clickText('button', 'Desativar');
            await confirmModal();
            note(`Ambiente de teste #${old} de rodada anterior interrompida desativado.`);
        }
    }
};

// CT-43 (H4 da homologação minuciosa): disparo e tickets. Script de diagnóstico próprio (eco_parametros.sh) com um
// parâmetro de cada tipo (TEXT com regex e obrigatório, NUMBER, DATE, SELECT e sigiloso); recusas do disparo pelo
// formulário real; script não homologado, ambiente inativo e script inativo pela URL; sigiloso mascarado no modal,
// no detalhe, no log e na auditoria; ticket sem saída; reexecução na auditoria; cancelamento em cada estado e
// perfil sem CANCEL_TICKET; /logs/chunk 400 e 404. Parâmetros hml_ct43_* e o ambiente HOMOLOG_CT43_ENV são
// reaproveitados de uma rodada para a outra.
const CT43_PARAMS = [
    { code: 'hml_ct43_texto', label: 'Texto CT-43', kind: 'TEXT', flag: '--texto', regex: '^[A-Z]{3}$', required: true },
    { code: 'hml_ct43_numero', label: 'Número CT-43', kind: 'NUMBER', flag: '--numero' },
    { code: 'hml_ct43_data', label: 'Data CT-43', kind: 'DATE', flag: '--data' },
    { code: 'hml_ct43_opcao', label: 'Opção CT-43', kind: 'SELECT', flag: '--opcao', options: { A: 'Opção A', B: 'Opção B' } },
    { code: 'hml_ct43_sigilo', label: 'Sigilo CT-43', kind: 'TEXT', sensitive: true },
];

async function ct43Parameter(p) {
    let pid = await idFromList(`/admin_parameters/index?code=${p.code}`, p.code, '/admin_parameters/form/');
    if (!pid) {
        await go('/admin_parameters/form');
        await fill('#field-code', p.code);
        await fill('#field-label', p.label);
        await fill('#field-component_type', p.kind);
        if (p.flag) await fill('#field-param_flag', p.flag);
        if (p.regex) await fill('#field-validation_regex', p.regex);
        if (p.options) await page.$eval('input[name="options_json"]', (e, v) => { e.value = v; }, JSON.stringify(p.options));
        if (p.sensitive) await page.$eval('#field-sensitive', (e) => { e.checked = true; });
        await submit('/admin_parameters/save');
        pid = await idFromList(`/admin_parameters/index?code=${p.code}`, p.code, '/admin_parameters/form/');
    } else {
        await go(`/admin_parameters/form/${pid}`);
        if (await hasButton('Reativar')) { await clickText('button', 'Reativar'); await confirmModal(); }
    }
    return pid;
}

// Abre o disparo e envia o formulário real com valores que o navegador não deixaria passar (tipo trocado para
// texto, opção inventada na lista, validação do navegador desligada): quem recusa é o servidor.
async function dispatchRaw(sid, env, values) {
    await go(`/tickets/new?script_id=${sid}&environment=${env}`);
    await page.evaluate((vals) => {
        const form = document.querySelector('#form-ticket');
        form.noValidate = true;
        const set = (el, v) => {
            if (el.tagName === 'SELECT') {
                if (!Array.from(el.options).some((x) => x.value === v)) {
                    const op = document.createElement('option'); op.value = v; op.textContent = v; el.appendChild(op);
                }
            } else if (el.type !== 'checkbox') {
                el.type = 'text';
            }
            el.value = v;
        };
        for (const [name, v] of Object.entries(vals)) {
            const el = form.querySelector(`[name="${name}"]`);
            if (el) set(el, v);
        }
    }, values);
    await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }), page.$eval('#form-ticket', (f) => f.submit())]);
    return text();
}

CTS['CT-43'] = async () => {
    begin('CT-43', 'Disparo e tickets (H4): validações do disparo, acesso pela URL, sigiloso mascarado, cancelamento em cada estado e log');
    await login('admin');
    const secret = 'Sg#' + require('crypto').randomBytes(10).toString('hex');
    const pids = {};
    for (const p of CT43_PARAMS) pids[p.code] = await ct43Parameter(p);
    check('Parâmetros hml_ct43_* (TEXT com regex, NUMBER, DATE, SELECT e sigiloso) cadastrados',
        CT43_PARAMS.every((p) => pids[p.code]), CT43_PARAMS.map((p) => `${p.code}=#${pids[p.code]}`).join(', '));
    const sid = await diagScript('diag_ct43', path.join(DIAG, 'eco_parametros.sh'), 'Diagnostico do CT-43 (disparo e tickets)');
    await go(`/admin_scripts/parameters/${sid}`);
    const links = CT43_PARAMS.map((p) => ({ parameter_id: pids[p.code], required: !!p.required, default_value_override: '', keep_secret: false }));
    await page.$eval('input[name="links_json"]', (e, v) => { e.value = v; }, JSON.stringify(links));
    await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }), page.$eval('form[action*="save_parameters"]', (f) => f.submit())]);
    const linked = await page.$eval('[data-links]', (e) => JSON.parse(e.getAttribute('data-links')).map((l) => l.code)).catch(() => []);
    check('Os cinco parâmetros vinculados ao diag_ct43 (texto obrigatório)', CT43_PARAMS.every((p) => linked.includes(p.code)), linked.join(','));

    // (1) Recusas do disparo: nada é criado, cada campo com a sua mensagem
    let t = await dispatchRaw(sid, 'GFPREPROD', { p_hml_ct43_texto: '', p_hml_ct43_numero: 'doze', p_hml_ct43_data: '2026-02-30',
        p_hml_ct43_opcao: 'ZZZ', p_hml_ct43_sigilo: 'abc' });
    const expected = ['O campo "Texto CT-43" é obrigatório.', 'O campo "Número CT-43" deve ser um número',
        'O campo "Data CT-43" deve ser uma data válida no formato AAAA-MM-DD.', 'Selecione uma opção válida para "Opção CT-43".',
        'O valor sigiloso precisa ter pelo menos 4 caracteres.'];
    const missing = expected.filter((m) => !t.includes(m));
    check('Obrigatório vazio, NUMBER, DATE e SELECT inválidos e sigiloso curto: cinco mensagens juntas, sem ticket',
        missing.length === 0 && !page.url().includes('/tickets/detail/'), missing.join(' | '));
    check('O valor sigiloso digitado não volta no formulário recusado', !(await page.content()).includes('value="abc"') &&
        (await page.$eval('[name="p_hml_ct43_sigilo"]', (e) => e.value).catch(() => '')) === '');
    await snap('Disparo recusado: cada campo com a sua mensagem', { full: true });
    t = await dispatchRaw(sid, 'GFPREPROD', { p_hml_ct43_texto: 'abc', scheduled_at: '2020-01-01T10:00' });
    check('Texto fora da regex e agendamento no passado: recusados', t.includes('O campo "Texto CT-43" não está no formato esperado.') &&
        t.includes('O horário escolhido já passou.'));
    t = await dispatchRaw(sid, 'GFPREPROD', { p_hml_ct43_texto: 'ABC', scheduled_at: '2099-01-01T10:00' });
    check('Agendamento além de 366 dias: recusado', t.includes('Escolha uma data até'));
    t = await dispatchRaw(sid, 'GFPREPROD', { p_hml_ct43_texto: 'ABC', scheduled_at: '31/12/2026 10:00' });
    check('Agendamento em formato inválido: recusado', t.includes('Informe uma data e hora válidas para o agendamento.'));

    // (2) Acesso pela URL: script não homologado no ambiente, ambiente inativo e script inativo
    let st = await go(`/tickets/new?script_id=${sid}&environment=CLONE1`);
    check('Script não homologado no ambiente (CLONE1) pela URL: 403', st === 403 && await has('Você não tem permissão para abrir esta página.'), 'status ' + st);
    await go(`/tickets/new?script_id=${sid}`);
    const envOpts = await page.$$eval('[name="environment"]', (els) => els.map((e) => e.value || e.getAttribute('value'))).catch(() => []);
    check('A escolha de ambiente do diag_ct43 só oferece GFPREPROD', !(await text()).includes('CLONE1'), envOpts.join(','));
    const envName = 'HOMOLOG_CT43_ENV';
    let eid = await idFromList(`/admin_environments/index?name=${envName}`, envName, '/admin_environments/form/');
    if (!eid) {
        await go('/admin_environments/form');
        await fill('#field-name', envName);
        await fill('#field-description', 'Ambiente da homologacao do CT-43 (sem agente; fica inativo)');
        await fill('#field-connection', 'db01.local:1521/svc');
        await submit('/admin_environments/save');
        eid = await idFromList(`/admin_environments/index?name=${envName}`, envName, '/admin_environments/form/');
    } else {
        await go(`/admin_environments/form/${eid}`);
        if (await hasButton('Reativar')) { await clickText('button', 'Reativar'); await confirmModal(); }
    }
    await setHomologation(sid, ['GFPREPROD', envName]);
    st = await go(`/tickets/new?script_id=${sid}&environment=${envName}`);
    const okActive = st === 200 && !!(await page.$('[name="p_hml_ct43_texto"]'));
    await go(`/admin_environments/form/${eid}`);
    if (await hasButton('Desativar')) { await clickText('button', 'Desativar'); await confirmModal(); }
    st = await go(`/tickets/new?script_id=${sid}&environment=${envName}`);
    check(`Ambiente ${envName}: abre o disparo ativo e, inativo, a mesma URL responde 403`, okActive && st === 403, 'status ' + st);
    await setHomologation(sid, ['GFPREPROD']);
    const sidOff = await diagScript('diag_ct43_inativo', path.join(DIAG, 'gerar_saida.sh'), 'Diagnostico do CT-43 (script inativo)');
    await deactivateScript(sidOff);
    st = await go(`/tickets/new?script_id=${sidOff}&environment=GFPREPROD`);
    check('Script inativo pela URL: 403', st === 403, 'status ' + st);
    await go(`/tickets/new?script_id=${sid}&environment=GFPREPROD`);
    const post = await browserPost('/tickets/create', 'valid', { script_id: String(sidOff), environment: 'GFPREPROD', priority: '2' });
    check('Script inativo por POST direto em /tickets/create: 403', post.status === 403, 'status ' + post.status);

    // (3) Prioridade 1 por quem não é administrador (op.prod, script do seed liberado ao OPERADOR)
    const seedSid = (state.scripts && state.scripts.gerar_hash_arquivo) ||
        await idFromList('/admin_scripts/index?name=gerar_hash_arquivo', 'gerar_hash_arquivo', '/admin_scripts/form/');
    await login('op.prod');
    t = await dispatchRaw(seedSid, 'GFPREPROD', { priority: '1' });
    check('op.prod com prioridade 1 forçada no formulário: "A prioridade 1 é exclusiva de administradores."',
        t.includes('A prioridade 1 é exclusiva de administradores.') && !page.url().includes('/tickets/detail/'));
    await login('admin');

    // (4) Ticket válido com sigiloso: mascarado no modal, no detalhe, no log e na auditoria; sem saída
    await go(`/tickets/new?script_id=${sid}&environment=GFPREPROD`);
    await fill('[name="p_hml_ct43_texto"]', 'ABC');
    await fill('[name="p_hml_ct43_numero"]', '12.5');
    await fill('[name="p_hml_ct43_data"]', '2026-12-31');
    await fill('[name="p_hml_ct43_opcao"]', 'B');
    await fill('[name="p_hml_ct43_sigilo"]', secret);
    await clickText('[data-component="ticketTrigger"] [data-action="open"]', 'Criar ticket', { wait: 1500 });
    const modal = await page.$$eval('.modal', (ms) => ms.filter((m) => m.getBoundingClientRect().width > 0).map((m) => m.innerText).join('\n'));
    check('Modal de confirmação: sigiloso como ****, sem o valor', modal.includes('****') && !modal.includes(secret) &&
        modal.includes('--texto ABC'), modal.replace(/\s+/g, ' ').slice(0, 160));
    await snap('Confirmação do disparo com o parâmetro sigiloso mascarado', { full: true });
    await confirmModal();
    const okId = await ticketFromUrl();
    const fin = okId ? await waitStatus(okId, ['Deu certo', 'Deu erro'], 120) : '';
    check(`Ticket #${okId} com os cinco parâmetros rodou até Deu certo`, fin === 'Deu certo', fin);
    await go(`/tickets/detail/${okId}`);
    let html = await page.content();
    check('Detalhe: sigiloso como ****, sem o valor no HTML', html.includes('****') && !html.includes(secret));
    const log = okId ? await fetchJson(`/logs/chunk?ticket_id=${okId}&offset=0`) : { data: null };
    const logText = (log.data && log.data.text) || '';
    check('Log: argumentos de cada tipo e SSS_PARAM_HML_CT43_SIGILO=****, sem o valor',
        logText.includes('--texto ABC') && logText.includes('--numero 12.5') && logText.includes('--data 2026-12-31') &&
        logText.includes('--opcao B') && logText.includes('SSS_PARAM_HML_CT43_SIGILO=****') && !logText.includes(secret),
        logText.split('\n').filter((l) => /argumentos=|SSS_PARAM_/.test(l)).join(' | ').slice(0, 200));
    await snap('Log do ticket com o parâmetro sigiloso mascarado', { full: true });
    check('Ticket sem saída: detalhe sem o quadro Saída', !(await has('Baixar tudo (.zip)')));
    st = await go(`/tickets/output/${okId}`);
    check('Ticket sem saída: /tickets/output responde 404', st === 404, 'status ' + st);

    // (5) Reexecução: o sigiloso segue mascarado e a trilha registra TICKET_RERUN
    await go(`/tickets/detail/${okId}`);
    await clickText('button', 'Rodar de novo');
    await confirmModal();
    const rerunId = await ticketFromUrl();
    check(`Reexecução #${rerunId} do ticket #${okId} criada`, !!rerunId && rerunId !== okId && await has(`criado como reexecução do ticket #${okId}`));
    const fin2 = rerunId ? await waitStatus(rerunId, ['Deu certo', 'Deu erro'], 120) : '';
    const log2 = rerunId ? await fetchJson(`/logs/chunk?ticket_id=${rerunId}&offset=0`) : { data: null };
    const log2Text = (log2.data && log2.data.text) || '';
    check('Reexecução rodou com o mesmo sigiloso, mascarado no log', fin2 === 'Deu certo' &&
        log2Text.includes('SSS_PARAM_HML_CT43_SIGILO=****') && !log2Text.includes(secret), fin2);
    await go('/audit/index?action=TICKET_RERUN');
    let trail = await page.$eval('table tbody', (b) => b.textContent).catch(() => '');
    check('Auditoria: TICKET_RERUN do ticket novo apontando o original, sem o sigiloso',
        trail.includes(String(rerunId)) && trail.includes(String(okId)) && !trail.includes(secret));
    await snap('Auditoria da reexecução (TICKET_RERUN)', { full: true });
    await go('/audit/index?action=TICKET_CREATE');
    trail = await page.$eval('table tbody', (b) => b.textContent).catch(() => '');
    check('Auditoria: TICKET_CREATE sem o sigiloso', trail.includes(String(okId)) && !trail.includes(secret));

    // (6) Cancelamento em cada estado
    // Esperando: ticket agendado para amanhã
    await go(`/tickets/new?script_id=${sid}&environment=GFPREPROD`);
    await fill('[name="p_hml_ct43_texto"]', 'XYZ');
    const tomorrow = new Date(Date.now() + 26 * 3600 * 1000);
    const pad = (n) => String(n).padStart(2, '0');
    await fill('#field-scheduled_at', `${tomorrow.getFullYear()}-${pad(tomorrow.getMonth() + 1)}-${pad(tomorrow.getDate())}T10:00`);
    await clickText('[data-component="ticketTrigger"] [data-action="open"]', 'Criar ticket', { wait: 1500 });
    await confirmModal();
    const flash = (await text()).match(/Ticket #(\d+) criado com sucesso\./);
    const pendId = flash ? parseInt(flash[1], 10) : null;
    check('Ticket agendado para amanhã criado (vai para a lista)', !!pendId && (await ticketState(pendId)) === 'Esperando', '#' + pendId);
    // consulta não tem CANCEL_TICKET: sem o botão e POST recusado
    await login('consulta');
    await go(`/tickets/detail/${pendId}`);
    const consultaSees = await has(`#${pendId}`);
    check('consulta (sem CANCEL_TICKET) vê o ticket Esperando sem o botão Cancelar este pedido',
        consultaSees && !(await has('Cancelar este pedido')));
    const denied = await browserPost('/tickets/cancel', 'valid', { ticket_id: String(pendId) });
    check('consulta: POST em /tickets/cancel com CSRF válido responde 403 e o ticket continua Esperando',
        denied.status === 403 && (await ticketState(pendId)) === 'Esperando', 'status ' + denied.status);
    await login('admin');
    await go(`/tickets/detail/${pendId}`);
    await clickText('button', 'Cancelar este pedido');
    await confirmModal();
    await expectText('Esperando: cancelado na hora ("Ticket cancelado.")', 'Ticket cancelado.');
    check('Ticket esperando passa a Cancelado', (await ticketState(pendId)) === 'Cancelado');
    await browserPost('/tickets/cancel', 'valid', { ticket_id: String(pendId) });
    await go(`/tickets/detail/${pendId}`);
    await expectText('Cancelar de novo um ticket encerrado: "O ticket já estava encerrado."', 'O ticket já estava encerrado.');
    // Rodando: script que espera até ser cancelado
    const sidWait = await diagScript('diag_ct43_espera', path.join(DIAG, 'esperar.sh'), 'Diagnostico do CT-43 (fica rodando)');
    const runId = await runDirect(sidWait, 'GFPREPROD', {});
    const running = runId ? await waitStatus(runId, ['Rodando'], 90) : '';
    check(`Ticket #${runId} rodando`, running === 'Rodando', running);
    await go(`/tickets/detail/${runId}`);
    await clickText('button', 'Cancelar este pedido');
    await confirmModal();
    await expectText('Rodando: "Cancelamento solicitado ao agente; ele vai encerrar a execução."',
        'Cancelamento solicitado ao agente; ele vai encerrar a execução.');
    await browserPost('/tickets/cancel', 'valid', { ticket_id: String(runId) });
    await go(`/tickets/detail/${runId}`);
    const again = await text();
    check('Pedir de novo: "O cancelamento já havia sido solicitado." (ou já encerrado, se o agente foi mais rápido)',
        again.includes('O cancelamento já havia sido solicitado.') || again.includes('O ticket já estava encerrado.'));
    const endRun = await waitStatus(runId, ['Cancelado'], 90);
    check('O agente encerra o ticket rodando como Cancelado', endRun === 'Cancelado', endRun);
    // Encerrado com sucesso: sem botão e o POST só avisa
    await go(`/tickets/detail/${okId}`);
    check(`Ticket #${okId} encerrado (Deu certo) sem o botão Cancelar este pedido`, !(await has('Cancelar este pedido')));
    await browserPost('/tickets/cancel', 'valid', { ticket_id: String(okId) });
    await go(`/tickets/detail/${okId}`);
    await expectText('POST de cancelamento num ticket que deu certo: "O ticket já estava encerrado."', 'O ticket já estava encerrado.');
    check(`Ticket #${okId} continua Deu certo`, (await ticketState(okId)) === 'Deu certo');

    // (7) /logs/chunk: 400 para offset inválido, 404 para ticket inexistente
    const bad = [];
    for (const [q, want] of [[`ticket_id=${okId}&offset=abc`, 400], [`ticket_id=${okId}&offset=-1`, 400],
        ['ticket_id=999999999&offset=0', 404], ['ticket_id=abc&offset=0', 404], ['offset=0', 404]]) {
        const r = await fetchJson(`/logs/chunk?${q}`);
        if (r.status !== want) bad.push(`${q} -> ${r.status} (esperado ${want})`);
    }
    check('/logs/chunk: offset abc e -1 respondem 400; ticket inexistente, inválido ou ausente responde 404', bad.length === 0, bad.join(' | '));

    // (8) Limpeza: scripts de diagnóstico desativados (parâmetros e ambiente reaproveitados na próxima rodada)
    check('Scripts diag_ct43 e diag_ct43_espera desativados ao final', (await deactivateScript(sid)) && (await deactivateScript(sidWait)));
};

// CT-44 (H5 da homologação minuciosa): agendamentos. Regras de cada tipo (única, diária, semanal, mensal e CRON)
// com início fixo em janeiro de 2027, para a prévia e a próxima execução serem conferidas data a data; recusas
// de cada campo (nada gravado); regra sem próxima execução; pausar e retomar com a trilha e os avisos de "já
// pausada" e "já ativa"; a política de execução perdida (misfire) visível na tela Configurações. Nenhuma regra
// roda durante o caso (todas começam em 2027 e ficam pausadas no fim, como as do ENCERRAMENTO).
const CT44_RULES = [
    { suffix: 'UNICA', type: 'ONCE', start: '2027-01-15T09:45', dates: ['15/01/2027 09:45'], desc: 'Uma vez, em 15/01/2027 09:45' },
    { suffix: 'DIARIA', type: 'DAILY', start: '2027-01-01T00:00', run: '06:00',
        dates: ['01/01/2027 06:00', '02/01/2027 06:00', '03/01/2027 06:00', '04/01/2027 06:00', '05/01/2027 06:00'], desc: 'Todos os dias às 06:00' },
    { suffix: 'SEMANAL', type: 'WEEKLY', start: '2027-01-04T00:00', run: '07:30', days: ['1', '3', '5'],
        dates: ['seg, 04/01/2027 07:30', 'qua, 06/01/2027 07:30', 'sex, 08/01/2027 07:30', 'seg, 11/01/2027 07:30', 'qua, 13/01/2027 07:30'],
        desc: 'Às 07:30, seg, qua, sex' },
    { suffix: 'MENSAL', type: 'MONTHLY', start: '2027-01-01T00:00', run: '08:00', day: '31',
        dates: ['31/01/2027 08:00', '28/02/2027 08:00', '31/03/2027 08:00', '30/04/2027 08:00', '31/05/2027 08:00'],
        desc: 'Às 08:00, no dia 31 de cada mês' },
    { suffix: 'CRON', type: 'CRON', start: '2027-01-04T00:00', cron: '*/15 8-18 * * 1-5',
        dates: ['04/01/2027 08:00', '04/01/2027 08:15', '04/01/2027 08:30', '04/01/2027 08:45', '04/01/2027 09:00'] },
];

// Preenche o formulário da regra (tipos trocados para texto: quem valida é o servidor) e devolve o texto da
// prévia das próximas execuções, sem gravar.
async function fillRule(r, name) {
    await page.evaluate((rule, n) => {
        const form = document.querySelector('#form-schedule');
        form.noValidate = true;
        const set = (sel, v) => {
            const el = form.querySelector(sel);
            if (!el) return;
            if (el.tagName !== 'SELECT') el.type = 'text';
            el.value = v;
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
        };
        set('[name="name"]', n);
        set('#field-recurrence_type', rule.type || '');
        if (rule.start !== undefined) set('#field-start_date', rule.start);
        if (rule.end !== undefined) set('#field-end_date', rule.end);
        if (rule.run !== undefined) set('#field-run_time', rule.run);
        if (rule.day !== undefined) set('#field-month_day', rule.day);
        if (rule.cron !== undefined) set('#field-cron_expression', rule.cron);
        for (const box of form.querySelectorAll('input[name="week_days"]')) {
            box.checked = (rule.days || []).includes(box.value);
            box.dispatchEvent(new Event('change', { bubbles: true }));
        }
    }, r, name);
    await sleep(2500);
    return page.$eval('.sss-preview-sch', (e) => e.innerText).catch(() => '');
}

async function saveRule() {
    await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }), page.$eval('#form-schedule', (f) => f.submit())]);
    return text();
}

async function ruleIdByName(name) {
    await go(`/schedules/index?name=${encodeURIComponent(name)}`);
    return page.$$eval('table tbody tr a', (as, n) => {
        const a = as.find((x) => x.closest('tr').innerText.includes(n) && /\/schedules\/form\/\d+/.test(x.getAttribute('href')));
        return a ? parseInt(a.getAttribute('href').match(/form\/(\d+)/)[1], 10) : null;
    }, name);
}

CTS['CT-44'] = async () => {
    begin('CT-44', 'Agendamentos (H5): tipos de regra com prévia e próxima execução, recusas, pausa e retomada na trilha e misfire');
    await login('admin');
    const sid = await diagScript('diag_ct44', path.join(DIAG, 'gerar_saida.sh'), 'Diagnostico do CT-44 (agendamentos)');
    const form = `/schedules/form?script_id=${sid}&environment=GFPREPROD`;
    const prefix = `${STAMP}_C44`;

    // (1) Recusas: cada campo com a sua mensagem e nada gravado
    const refusals = [
        ['Sem nome', { type: 'DAILY', run: '06:00' }, '', 'Informe o nome da regra.'],
        ['Sem tipo de recorrência', { type: '' }, 'SEMTIPO', 'Selecione o tipo de recorrência.'],
        ['Única sem data e hora', { type: 'ONCE', start: '' }, 'UNICA_SEM_DATA', 'Informe a data e hora da execução.'],
        ['Início com segundos', { type: 'DAILY', run: '06:00', start: '2027-01-01T08:00:30' }, 'SEGUNDOS', 'Informe uma data e hora válidas.'],
        ['Início em formato brasileiro', { type: 'DAILY', run: '06:00', start: '01/01/2027 08:00' }, 'FORMATO', 'Informe uma data e hora válidas.'],
        ['Fim antes do início', { type: 'DAILY', run: '06:00', start: '2027-01-10T00:00', end: '2027-01-05T00:00' }, 'FIM_ANTES',
            'A data de fim não pode ser anterior à de início.'],
        ['Horário 25:00', { type: 'DAILY', run: '25:00', start: '2027-01-01T00:00' }, 'HORA', 'Horário inválido; use HH:MM (00:00 a 23:59).'],
        ['Semanal sem dias', { type: 'WEEKLY', run: '07:30', start: '2027-01-04T00:00', days: [] }, 'SEM_DIAS', 'Campo obrigatório para recorrência'],
        ['Mensal no dia 32', { type: 'MONTHLY', run: '08:00', day: '32', start: '2027-01-01T00:00' }, 'DIA32', 'Dia do mês deve estar entre 1 e 31.'],
        ['Diária com o fim antes da primeira execução', { type: 'DAILY', run: '06:00', start: '2027-01-01T10:00', end: '2027-01-01T11:00' },
            'SEM_PROXIMA', 'A regra não tem próxima execução.'],
    ];
    for (const [label, rule, suffix, message] of refusals) {
        await go(form);
        const name = suffix ? `${prefix}_${suffix}` : '';
        await fillRule(rule, name);
        const t = await saveRule();
        const created = suffix ? await ruleIdByName(name) : null;
        check(`${label}: recusado com "${message}" e nada gravado`, t.includes(message) && !created, created ? `gravou #${created}` : '');
        if (suffix === 'FIM_ANTES') await snap('Regra recusada: fim antes do início', { full: true });
    }

    // (2) Uma regra de cada tipo: prévia, descrição e próxima execução na lista
    const ids = {};
    for (const r of CT44_RULES) {
        const name = `${prefix}_${r.suffix}`;
        let rid = await ruleIdByName(name);
        await go(rid ? `/schedules/form/${rid}` : form);
        const preview = await fillRule(r, name);
        const missing = r.dates.filter((d) => !preview.includes(d));
        check(`${r.suffix}: prévia com as ${r.dates.length} próxima(s) execução(ões) esperada(s)${r.desc ? ` e "${r.desc}"` : ''}`,
            missing.length === 0 && (!r.desc || preview.includes(r.desc)), missing.length ? 'faltou: ' + missing.join(', ') : '');
        if (r.suffix === 'MENSAL') await snap('Prévia da regra mensal no dia 31: fevereiro e abril no último dia', { full: true });
        const t = await saveRule();
        rid = await ruleIdByName(name);
        ids[r.suffix] = rid;
        const row = rid ? await scheduleRow(name) : '';
        check(`${r.suffix}: regra gravada, com a primeira data da prévia como próxima execução na lista`,
            t.includes('Regra de agendamento salva com sucesso.') && !!rid && row.includes(r.dates[0].replace(/^[a-zçá]{3}, /, '')),
            row.replace(/\s+/g, ' ').slice(0, 200));
    }
    await go(`/schedules/index?name=${prefix}`);
    await snap('Lista com uma regra de cada tipo e a próxima execução', { full: true });
    await go(`/schedules/form/${ids.UNICA}`);
    check('Única: o campo Fim não se aplica (gravado vazio)', (await page.$eval('#field-end_date', (e) => e.value).catch(() => 'x')) === '');

    // (3) Pausar e retomar: mensagens, avisos de repetição e trilha
    const rid = ids.SEMANAL;
    const rname = `${prefix}_SEMANAL`;
    await go(`/schedules/index?name=${rname}`);
    await ruleAction(page, 'pause', rid);
    await expectText('Pausar: "Regra ... pausada." e situação Pausado', `Regra ${rname} pausada.`, 'Pausado');
    await browserPost('/schedules/pause', 'valid', { id: String(rid) });
    await go(`/schedules/index?name=${rname}`);
    await expectText('Pausar de novo: "A regra já está pausada."', 'A regra já está pausada.');
    await ruleAction(page, 'resume', rid);
    await expectText('Retomar: "Regra ... retomada."', `Regra ${rname} retomada.`);
    const row = await scheduleRow(rname);
    check('Retomada: ativa e com a próxima execução recalculada (04/01/2027 07:30)', row.includes('04/01/2027 07:30') && !row.includes('Pausado'),
        row.replace(/\s+/g, ' ').slice(0, 160));
    await browserPost('/schedules/resume', 'valid', { id: String(rid) });
    await go(`/schedules/index?name=${rname}`);
    await expectText('Retomar de novo: "A regra já está ativa."', 'A regra já está ativa.');
    await go(`/audit/index?entity=tbsss_schedules&entity_id=${rid}`);
    const trail = await page.$eval('table tbody', (b) => b.textContent).catch(() => '');
    check('Trilha da regra: inclusão, pausa (SCHEDULE_PAUSE, active Y -> N, MANUAL) e retomada (UPDATE, active N -> Y)',
        trail.includes('CREATE') && trail.includes('SCHEDULE_PAUSE') && trail.includes('MANUAL') && trail.includes('active: Y -> N') &&
        trail.includes('active: N -> Y'), trail.replace(/\s+/g, ' ').slice(0, 240));
    await snap('Trilha da regra: inclusão, pausa e retomada', { full: true });

    // (4) Política de execução perdida (misfire) visível na tela Configurações
    await go('/admin_settings/index');
    const settings = await text();
    const policy = (settings.match(/Execução perdida dos agendamentos[\s\S]{0,400}?(RUN_ONCE|SKIP)/) || [])[1] || '';
    check('Configurações mostra a política de execução perdida (RUN_ONCE ou SKIP) com a explicação',
        !!policy && settings.includes('RUN_ONCE roda uma vez só; SKIP pula para a próxima.'), 'em vigor: ' + policy);
    note('A frase da Agenda para uma regra atrasada ("passou do horário e será pulada") só aparece com o agente parado; '
        + 'fica para o caso das situações disruptivas (H8b). Prioridade 1 recusada a quem não é administrador: nenhum '
        + 'perfil do seed tem MANAGE_SCHEDULES sem ser administrador (coberta pelos testes automatizados).');

    // (5) Limpeza: regras pausadas (ficam como evidência) e script desativado
    // Pausa as regras _C44_ ainda ativas: as desta rodada e as de uma rodada anterior interrompida.
    for (let i = 0; i < 20; i++) {
        await go('/schedules/index?name=_C44_&size=100');
        const pending = await page.$$eval('form[action*="/schedules/pause"] input[name="id"]', (es) => es.map((e) => e.value));
        if (!pending.length) break;
        await ruleAction(page, 'pause', pending[0]);
    }
    await go('/schedules/index?name=_C44_&size=100');
    const active = await page.$$eval('form[action*="/schedules/pause"]', (fs) => fs.length);
    check('Regras do CT-44 (desta rodada e de rodadas interrompidas) pausadas ao final', active === 0 && Object.keys(ids).length === 5,
        `${active} ativa(s)`);
    check('Script diag_ct44 desativado ao final', await deactivateScript(sid));
};

// CT-45 (H6 da homologação minuciosa): arquivos. Diretório de Upload sem envio, download ou exclusão (botões
// ocultos e rota recusada), diretório inativo, limite de 20 níveis de subpastas (inclusive na Nova Pasta) e
// visualização acima de 512 KiB em Arquivos de Scripts. O diretório HOMOLOG_C45 é reaproveitado entre rodadas
// e fica inativo ao final; as pastas criadas no disco são apagadas.
const C45_CODE = 'HOMOLOG_C45';
const C45_DEEP_MSG = 'O limite é de 20 níveis de subpastas; não dá para abrir nem criar pasta além dele.';

// Envio de arquivo (multipart) pela sessão do navegador, com o token CSRF da página.
async function browserUpload(route, fields, fileName, content) {
    return page.evaluate(async (url, extra, fname, body) => {
        const meta = document.querySelector('meta[name="csrf-token"]');
        const token = meta ? meta.content : '';
        const fd = new FormData();
        Object.keys(extra).forEach((k) => fd.append(k, extra[k]));
        fd.append('_csrf', token);
        fd.append('file', new Blob([body]), fname);
        const r = await fetch(url, { method: 'POST', credentials: 'same-origin', body: fd, redirect: 'manual',
            headers: { 'X-CSRF-Token': token } });
        return { status: r.status };
    }, APP_PATH + route, fields, fileName, content);
}

// Grava as permissões e a situação do HOMOLOG_C45 pela tela de cadastro.
async function ct45Flags(dirId, up, dl, del, active) {
    await go(`/admin_upload_dirs/form/${dirId}`);
    for (const [fid, v] of [['#field-allow_upload', up], ['#field-allow_download', dl], ['#field-allow_delete', del],
        ['#field-active', active]]) {
        await page.$eval(fid, (e, val) => { e.checked = val; }, v);
    }
    await submit('/admin_upload_dirs/save');
    return has('Diretório de Upload salvo com sucesso.');
}

// Botões e formulários de ação visíveis no File Explorer.
async function ct45Buttons() {
    return page.evaluate(() => ({
        mkdir: !!document.querySelector('[data-action="open-mkdir"]'),
        send: !!document.querySelector('form[action*="/upload/send"]'),
        download: document.querySelectorAll('a[href*="/upload/download?"]').length,
        zip: document.querySelectorAll('a[href*="/upload/download_zip"]').length,
        del: document.querySelectorAll('[data-action="open-delete"]').length,
    }));
}

CTS['CT-45'] = async () => {
    begin('CT-45', 'Arquivos (H6): diretório sem envio, download ou exclusão, diretório inativo, limite de 20 níveis e visualização acima de 512 KiB');
    const rel = 'homolog_c45';
    const dirDisk = path.join(SHARED_BASE, rel);
    const sfFolder = 'homolog_c45';
    const sfDisk = path.join(SCRIPT_BASE, sfFolder);
    const levels = Array.from({ length: 20 }, (_, i) => `n${String(i + 1).padStart(2, '0')}`);
    const deep = levels.join('/');
    let dirId = null;
    try {
        // (0) Diretório HOMOLOG_C45 com tudo liberado, pasta limpa, um arquivo e uma subpasta
        await login('admin');
        dirId = await idFromList(`/admin_upload_dirs/index?code=${C45_CODE}`, C45_CODE, '/admin_upload_dirs/form/');
        if (!dirId) {
            await go('/admin_upload_dirs/form');
            await fill('#field-code', C45_CODE);
            await fill('#field-name', 'Homologacao CT-45');
            await fill('#field-path', rel);
            for (const fid of ['#field-allow_upload', '#field-allow_download', '#field-allow_delete']) {
                await page.$eval(fid, (e) => { e.checked = true; });
            }
            await submit('/admin_upload_dirs/save');
            if (await page.$('button[name="confirm_create"][value="Y"]')) {
                await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
                    page.click('button[name="confirm_create"][value="Y"]')]);
            }
            dirId = await idFromList(`/admin_upload_dirs/index?code=${C45_CODE}`, C45_CODE, '/admin_upload_dirs/form/');
        }
        check(`Diretório ${C45_CODE} cadastrado (${rel} em var/shared)`, !!dirId, dirId ? '#' + dirId : 'ausente');
        if (!dirId) return;
        check('Diretório liberado para envio, download e exclusão', await ct45Flags(dirId, true, true, true, true));
        for (const n of dfs.readdirSync(dirDisk)) dfs.rmRfSync(path.join(dirDisk, n));
        dfs.writeFileSync(path.join(dirDisk, 'amostra.txt'), 'linha-homolog-ct45\n');
        await login(USR_RESTRITO);
        await go(`/upload/index?dir_id=${dirId}`);
        await browserPost('/upload/mkdir', 'valid', { dir_id: dirId, subpath: '', folder_name: 'pasta_a' });
        await go(`/upload/index?dir_id=${dirId}`);
        const all = await ct45Buttons();
        check('Tudo liberado: Nova Pasta, envio, Baixar, Baixar .zip e Excluir aparecem',
            all.mkdir && all.send && all.download === 1 && all.zip === 2 && all.del === 2, JSON.stringify(all));

        // (1) Envio, download e exclusão = N: botões somem e as rotas recusam com 403, sem tocar no disco
        await login('admin');
        check('Permissões de envio, download e exclusão desligadas', await ct45Flags(dirId, false, false, false, true));
        await go(`/admin_upload_dirs/index?code=${C45_CODE}`);
        await expectText('Lista mostra o diretório ativo sem operações liberadas', C45_CODE, 'Ativo');
        await login(USR_RESTRITO);
        await go(`/upload/index?dir_id=${dirId}`);
        await expectText('A navegação continua: o arquivo e a subpasta aparecem', 'amostra.txt', 'pasta_a');
        const none = await ct45Buttons();
        check('Sem permissões: nenhum botão de Nova Pasta, envio, Baixar, Baixar .zip ou Excluir',
            !none.mkdir && !none.send && none.download === 0 && none.zip === 0 && none.del === 0, JSON.stringify(none));
        await snap('Upload: diretório sem envio, download nem exclusão (só navegação)', { full: true });
        const mk = await browserPost('/upload/mkdir', 'valid', { dir_id: dirId, subpath: '', folder_name: 'proibida' });
        check('Nova Pasta pela rota: 403 e nada criado', mk.status === 403 && !dfs.existsSync(path.join(dirDisk, 'proibida')),
            'status ' + mk.status);
        const up = await browserUpload('/upload/send', { dir_id: dirId, subpath: '' }, 'proibido.txt', 'x\n');
        check('Envio pela rota: 403 e nada gravado', up.status === 403 && !dfs.existsSync(path.join(dirDisk, 'proibido.txt')),
            'status ' + up.status);
        const dl = await fetchInfo(`/upload/download?dir_id=${dirId}&subpath=&name=amostra.txt`);
        const zp = await fetchInfo(`/upload/download_zip?dir_id=${dirId}&subpath=pasta_a`);
        check('Download e download .zip pela rota: 403', dl.status === 403 && zp.status === 403, `${dl.status} ${zp.status}`);
        const rm = await browserPost('/upload/delete', 'valid', { dir_id: dirId, subpath: '', name: 'amostra.txt' });
        check('Exclusão pela rota: 403 e o arquivo continua no disco',
            rm.status === 403 && dfs.existsSync(path.join(dirDisk, 'amostra.txt')), 'status ' + rm.status);

        // (2) Cada permissão sozinha mostra só os botões dela
        await login('admin');
        await ct45Flags(dirId, false, true, false, true);
        await login(USR_RESTRITO);
        await go(`/upload/index?dir_id=${dirId}`);
        const onlyDl = await ct45Buttons();
        check('Só download: Baixar e Baixar .zip aparecem; Nova Pasta, envio e Excluir não',
            !onlyDl.mkdir && !onlyDl.send && onlyDl.download === 1 && onlyDl.zip === 2 && onlyDl.del === 0,
            JSON.stringify(onlyDl));
        const dlOk = await fetchInfo(`/upload/download?dir_id=${dirId}&subpath=&name=amostra.txt`);
        check('Só download: o arquivo baixa (200, conteúdo certo)', dlOk.status === 200 && dlOk.text.startsWith('linha-homolog-ct45'),
            'status ' + dlOk.status);
        await login('admin');
        await ct45Flags(dirId, true, false, false, true);
        await login(USR_RESTRITO);
        await go(`/upload/index?dir_id=${dirId}`);
        const onlyUp = await ct45Buttons();
        check('Só envio: Nova Pasta e envio aparecem; Baixar e Excluir não',
            onlyUp.mkdir && onlyUp.send && onlyUp.download === 0 && onlyUp.zip === 0 && onlyUp.del === 0, JSON.stringify(onlyUp));
        await snap('Upload: diretório só com envio (sem Baixar nem Excluir)', { full: true });
        await login('admin');
        await ct45Flags(dirId, false, false, true, true);
        await login(USR_RESTRITO);
        await go(`/upload/index?dir_id=${dirId}`);
        const onlyDel = await ct45Buttons();
        check('Só exclusão: Excluir aparece; Nova Pasta, envio e Baixar não',
            !onlyDel.mkdir && !onlyDel.send && onlyDel.download === 0 && onlyDel.zip === 0 && onlyDel.del === 2,
            JSON.stringify(onlyDel));

        // (3) Diretório inativo: some do seletor e as rotas respondem 404
        await login('admin');
        check('Diretório desativado com tudo liberado', await ct45Flags(dirId, true, true, true, false));
        await go(`/admin_upload_dirs/index?code=${C45_CODE}`);
        await expectText('Lista mostra o diretório inativo', C45_CODE, 'Inativo');
        await login(USR_RESTRITO);
        await go('/upload/index');
        const options = await page.$$eval('#upload-dir-select option', (os) => os.map((o) => o.value));
        check('Diretório inativo fora do seletor do File Explorer', !options.includes(String(dirId)), options.join(','));
        check('Diretório inativo pela URL: 404', (await go(`/upload/index?dir_id=${dirId}`)) === 404);
        await snap('Upload: diretório inativo responde 404 pela URL');
        await go('/upload/index');  // página com o token CSRF (a de erro 404 não tem)
        const dlOff = await fetchInfo(`/upload/download?dir_id=${dirId}&subpath=&name=amostra.txt`);
        const mkOff = await browserPost('/upload/mkdir', 'valid', { dir_id: dirId, subpath: '', folder_name: 'inativo' });
        check('Diretório inativo: download e Nova Pasta pela rota respondem 404, sem criar nada',
            dlOff.status === 404 && mkOff.status === 404 && !dfs.existsSync(path.join(dirDisk, 'inativo')),
            `${dlOff.status} ${mkOff.status}`);

        // (4) Limite de 20 níveis no Upload: o nível 20 abre; Nova Pasta nele e o nível 21 são recusados
        await login('admin');
        await ct45Flags(dirId, true, true, true, true);
        await login(USR_RESTRITO);
        await go(`/upload/index?dir_id=${dirId}`);
        for (let i = 0; i < levels.length; i++) {
            await browserPost('/upload/mkdir', 'valid', { dir_id: dirId, subpath: levels.slice(0, i).join('/'),
                folder_name: levels[i] });
        }
        check('20 níveis de subpastas criados pela rota Nova Pasta', dfs.existsSync(path.join(dirDisk, ...levels)));
        await go(`/upload/index?dir_id=${dirId}&subpath=${encodeURIComponent(deep)}`);
        await expectText('O nível 20 abre, com o caminho no breadcrumb e Subir um nível', 'n19', 'n20', 'Subir um nível',
            'Esta pasta está vazia.');
        await page.click('[data-action="open-mkdir"]');
        await sleep(400);
        await fill('#mkdir-name', 'n21');
        await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
            page.click('form[action*="/upload/mkdir"] button[type="submit"]')]);
        await expectText('Nova Pasta no nível 20 recusada com a mensagem do limite', C45_DEEP_MSG);
        check('Pasta do nível 21 não foi criada no disco', !dfs.existsSync(path.join(dirDisk, ...levels, 'n21')));
        await snap('Upload: Nova Pasta recusada no nível 20 (limite de 20 níveis)', { full: true });
        await go(`/upload/index?dir_id=${dirId}&subpath=${encodeURIComponent(deep + '/n21')}`);
        await expectText('Caminho com 21 níveis pela URL: a tela explica o limite', C45_DEEP_MSG);

        // (5) Limite de 20 níveis em Arquivos de Scripts
        await login('admin');
        dfs.rmRfSync(sfDisk);
        await go('/script_files/index');
        const sfLevels = [sfFolder].concat(levels.slice(1));
        for (let i = 0; i < sfLevels.length; i++) {
            await browserPost('/script_files/mkdir', 'valid', { subpath: sfLevels.slice(0, i).join('/'), folder_name: sfLevels[i] });
        }
        check('Arquivos de Scripts: 20 níveis criados pela rota Nova Pasta', dfs.existsSync(path.join(SCRIPT_BASE, ...sfLevels)));
        await go(`/script_files/index?subpath=${encodeURIComponent(sfLevels.join('/'))}`);
        await expectText('Arquivos de Scripts: o nível 20 abre', 'n20', 'Subir um nível');
        const sfMk = await browserPost('/script_files/mkdir', 'valid', { subpath: sfLevels.join('/'), folder_name: 'n21' });
        await go(`/script_files/index?subpath=${encodeURIComponent(sfLevels.join('/'))}`);
        await expectText('Arquivos de Scripts: Nova Pasta no nível 20 recusada com a mensagem do limite', C45_DEEP_MSG);
        check('Arquivos de Scripts: pasta do nível 21 não foi criada no disco',
            !dfs.existsSync(path.join(SCRIPT_BASE, ...sfLevels, 'n21')), 'status ' + sfMk.status);
        await go(`/script_files/index?subpath=${encodeURIComponent(sfLevels.join('/') + '/n21')}`);
        await expectText('Arquivos de Scripts: caminho com 21 níveis pela URL explica o limite', C45_DEEP_MSG);
        dfs.rmRfSync(path.join(sfDisk, 'n02'));

        // (6) Visualização: até 512 KiB abre; acima disso o botão some e a rota responde 415; binário é recusado
        const limit = 512 * 1024;
        dfs.writeFileSync(path.join(sfDisk, 'no_limite.txt'), 'a'.repeat(limit - 1) + '\n');
        dfs.writeFileSync(path.join(sfDisk, 'acima.txt'), 'b'.repeat(600 * 1024));
        dfs.writeFileSync(path.join(sfDisk, 'binario.dat'), Buffer.from([0x61, 0x00, 0x62, 0x0a]));
        await go(`/script_files/index?subpath=${sfFolder}`);
        const viewBtns = await page.$$eval('button[data-action="open-view"]', (bs) => bs.map((b) => b.getAttribute('data-name')));
        check('Visualizar aparece para o arquivo de 512 KiB e some para o de 600 KiB',
            viewBtns.includes('no_limite.txt') && !viewBtns.includes('acima.txt'), viewBtns.join(','));
        check('O arquivo de 600 KiB continua com Baixar',
            !!(await page.$(`a[href*="/script_files/download?"][href*="name=acima.txt"]`)));
        await page.click('button[data-action="open-view"][data-name="no_limite.txt"]');
        await sleep(1500);
        await expectText('Arquivo de exatamente 512 KiB abre no visualizador', `${sfFolder}/no_limite.txt (${limit} bytes)`);
        await snap('Arquivos de Scripts: arquivo de 512 KiB no visualizador');
        await page.click('[data-action="close-view"]');
        await sleep(300);
        const big = await fetchJson(`/script_files/view?subpath=${sfFolder}&name=acima.txt`);
        check('Rota de visualização do arquivo de 600 KiB: 415 com mensagem acentuada',
            big.status === 415 && big.data && big.data.error === 'Arquivo acima do limite de visualização (512 KiB); use Baixar.',
            `${big.status} ${big.data && big.data.error}`);
        await page.click('button[data-action="open-view"][data-name="binario.dat"]');
        await sleep(1500);
        await expectText('Arquivo binário: o visualizador explica e manda baixar', 'Arquivo binário não pode ser visualizado; use Baixar.');
        await snap('Arquivos de Scripts: arquivo binário recusado no visualizador');
        await page.click('[data-action="close-view"]');
        const bigDl = await fetchInfo(`/script_files/download?subpath=${sfFolder}&name=acima.txt`);
        check('Download do arquivo de 600 KiB: 200 com o tamanho inteiro', bigDl.status === 200 && bigDl.len === 600 * 1024,
            `${bigDl.status} ${bigDl.len} bytes`);
    } finally {
        // (7) Limpeza: pastas apagadas do disco e HOMOLOG_C45 inativo (reaproveitado na próxima rodada)
        dfs.rmRfSync(sfDisk);
        if (dfs.existsSync(dirDisk)) for (const n of dfs.readdirSync(dirDisk)) dfs.rmRfSync(path.join(dirDisk, n));
        if (dirId) {
            await login('admin');
            await ct45Flags(dirId, true, true, true, false);
            await go(`/admin_upload_dirs/index?code=${C45_CODE}`);
            check(`Limpeza: pastas do caso apagadas e ${C45_CODE} inativo`,
                !dfs.existsSync(sfDisk) && dfs.readdirSync(dirDisk).length === 0 && await has(C45_CODE, 'Inativo'));
        }
    }
};

// CT-46 (H7 da homologação minuciosa): interface. Telas principais em 360 px sem rolagem horizontal e no tema
// escuro sem fundo claro esquecido; árvore de Rodar um script com o estado guardado na sessão da aba;
// ordenação da lista de tickets (aria-sort); painel de agentes com atualização automática e falha simulada.
const CT46_PAGES = ['/default/index', '/tickets/catalog', '/tickets/index', '/schedules/agenda', '/schedules/index',
    '/audit/agents', '/audit/index', '/outputs/index', '/upload/index', '/inputs/index', '/exec_groups/index', '/admin_users/index',
    '/admin_profiles/index', '/admin_environments/index', '/admin_agent_envs/index', '/admin_scripts/index',
    '/script_files/index', '/admin_parameters/index', '/admin_param_records/index', '/admin_exec_groups/index',
    '/admin_upload_dirs/index', '/admin_settings/index', '/docs/manual', '/default/permissions'];

// Largura da página e os elementos que passam da tela (para o detalhe do NAO OK).
async function ct46Overflow() {
    return page.evaluate(() => {
        const vw = document.documentElement.clientWidth;
        const wide = [];
        document.querySelectorAll('body *').forEach((e) => {
            const r = e.getBoundingClientRect();
            if (r.width > 0 && r.right > vw + 1 && !e.closest('.table-responsive, pre, .sss-scroll-x')) {
                wide.push((e.tagName + '.' + String(e.className || '').split(' ')[0] + '#' + (e.id || '')).slice(0, 60));
            }
        });
        return { width: document.documentElement.scrollWidth, vw, wide: wide.slice(0, 4) };
    });
}

// Tema escuro: fundo da página escuro, texto claro e nenhum bloco visível com fundo branco.
async function ct46Dark() {
    return page.evaluate(() => {
        const lum = (c) => {
            const m = c.match(/rgba?\(([\d.]+), ([\d.]+), ([\d.]+)(?:, ([\d.]+))?\)/);
            if (!m || (m[4] !== undefined && Number(m[4]) === 0)) return null;
            return (0.2126 * m[1] + 0.7152 * m[2] + 0.0722 * m[3]) / 255;
        };
        const body = getComputedStyle(document.body);
        const light = [];
        document.querySelectorAll('main *, .sss-card, .table, .form-control, .form-select').forEach((e) => {
            const r = e.getBoundingClientRect();
            const l = lum(getComputedStyle(e).backgroundColor);
            if (r.width > 0 && r.height > 0 && l !== null && l > 0.85 && !e.closest('.alert, .badge, .btn, .sss-env-banner')) {
                light.push((e.tagName + '.' + String(e.className || '').split(' ')[0]).slice(0, 50));
            }
        });
        return { theme: document.documentElement.getAttribute('data-bs-theme'), bg: lum(body.backgroundColor),
            fg: lum(body.color), light: Array.from(new Set(light)).slice(0, 4) };
    });
}

CTS['CT-46'] = async () => {
    begin('CT-46', 'Interface (H7): 360 px e tema escuro nas telas principais, árvore de Rodar um script, ordenação e painel de agentes');
    await login('admin');

    // (1) 360, 414, 768, 1024 e 1440 px (README §2.4): nenhuma tela principal com rolagem horizontal
    // (tabelas largas rolam dentro do próprio quadro; caminhos longos quebram a linha)
    for (const w of [1440, 1024, 768, 414, 360]) {
        if (w === 360) await setViewport('mobile');
        else await page.setViewport({ width: w, height: 900, isMobile: w < 768, hasTouch: w < 768 });
        const wideErr = [];
        for (const p of CT46_PAGES) {
            await go(p);
            const o = await ct46Overflow();
            if (o.width > o.vw) wideErr.push(`${p} ${o.width}px ${o.wide.join(',')}`);
        }
        check(`${w} px: ${CT46_PAGES.length} telas principais sem rolagem horizontal`, wideErr.length === 0, wideErr.join(' | '));
    }
    await go('/tickets/index');
    await snap('Lista de tickets em 360 px (tabela rola dentro do quadro)', { full: true });

    // (2) Tema escuro: as mesmas telas com fundo escuro, texto claro e sem bloco branco
    await setViewport('dark');
    const darkErr = [];
    for (const p of CT46_PAGES) {
        await go(p);
        const d = await ct46Dark();
        if (d.theme !== 'dark' || d.bg === null || d.bg > 0.3 || d.fg < 0.6 || d.light.length) {
            darkErr.push(`${p} tema=${d.theme} fundo=${d.bg && d.bg.toFixed(2)} texto=${d.fg && d.fg.toFixed(2)} ${d.light.join(',')}`);
        }
    }
    check(`Tema escuro: ${CT46_PAGES.length} telas com fundo escuro, texto claro e nenhum bloco branco`, darkErr.length === 0,
        darkErr.join(' | '));
    await go('/admin_settings/index');
    await snap('Tema escuro: tela Configurações', { full: true });
    await setViewport('desktop');

    // (3) Rodar um script: árvore recolhida, estado aberto guardado na aba (sessionStorage), busca e nova aba.
    // Na rodada completa, casos anteriores já abriram a árvore nesta aba: o estado guardado é limpo antes.
    await go('/tickets/catalog');
    await page.evaluate(() => Object.keys(sessionStorage).filter((k) => k.startsWith('sss_catalog_open_nodes:'))
        .forEach((k) => sessionStorage.removeItem(k)));
    await page.reload({ waitUntil: 'networkidle0' });
    const treeState = () => page.evaluate(() => {
        const lvl1 = Array.from(document.querySelectorAll('.sss-tree-level-1'));
        const open = (n) => n.querySelector('[data-action="toggleNode"]').getAttribute('aria-expanded') === 'true';
        const key = Object.keys(sessionStorage).find((k) => k.startsWith('sss_catalog_open_nodes:'));
        return { total: lvl1.length, open: lvl1.filter(open).map((n) => n.getAttribute('data-node-key')),
            first: lvl1.length ? lvl1[0].getAttribute('data-node-key') : null,
            stored: key ? JSON.parse(sessionStorage.getItem(key)) : null,
            visible: Array.from(document.querySelectorAll('li.sss-card-routine')).filter((c) => c.offsetParent !== null).length };
    });
    let ts = await treeState();
    check('Rodar um script: árvore abre recolhida', ts.total > 0 && ts.open.length === 0, `${ts.total} grupo(s), ${ts.open.length} aberto(s)`);
    await page.click('.sss-tree-level-1 [data-action="toggleNode"]');
    await sleep(300);
    ts = await treeState();
    check('Abrir o primeiro grupo guarda o estado na sessão da aba',
        ts.open.length === 1 && ts.open[0] === ts.first && ts.stored && ts.stored[ts.first] === true, JSON.stringify(ts.stored));
    await page.reload({ waitUntil: 'networkidle0' });
    ts = await treeState();
    check('Ao recarregar, o grupo aberto continua aberto', ts.open.length === 1 && ts.open[0] === ts.first, ts.open.join(','));
    await page.type('#search-routine', 'gerar_hash');
    await sleep(500);
    ts = await treeState();
    check('Busca abre sozinha os grupos com a rotina e esconde as demais', ts.visible >= 1 && ts.visible < 50 &&
        await page.$eval('[data-ref="noResult"]', (e) => e.hidden), `${ts.visible} rotina(s) visível(is)`);
    await snap('Rodar um script: busca abre os grupos da rotina encontrada');
    await page.$eval('#search-routine', (e) => { e.value = ''; });
    await page.type('#search-routine', 'zz_rotina_inexistente');
    await sleep(500);
    check('Busca sem resultado: "Nenhuma rotina corresponde à busca."',
        await page.$eval('[data-ref="noResult"]', (e) => !e.hidden && e.textContent.includes('Nenhuma rotina corresponde à busca.')));
    await page.$eval('#search-routine', (e) => { e.value = ''; e.dispatchEvent(new Event('input', { bubbles: true })); });
    await sleep(500);
    ts = await treeState();
    check('Limpar a busca volta ao estado manual (só o grupo aberto antes)', ts.open.length === 1 && ts.open[0] === ts.first,
        ts.open.join(','));
    const tab2 = await browser.newPage();
    await tab2.setViewport({ width: 1280, height: 900 });
    await tab2.goto(BASE_URL + '/tickets/catalog', { waitUntil: 'networkidle0' });
    const open2 = await tab2.$$eval('.sss-tree-level-1 > .sss-tree-node-header [aria-expanded="true"], .sss-tree-level-1 [data-action="toggleNode"][aria-expanded="true"]',
        (es) => es.length);
    check('Outra aba abre a árvore recolhida (o estado é só da aba)', open2 === 0, `${open2} aberto(s)`);
    await tab2.close();
    await page.click('[data-action="collapseAll"]');
    await sleep(300);
    ts = await treeState();
    check('Recolher tudo fecha os grupos e limpa o estado guardado',
        ts.open.length === 0 && ts.stored && Object.keys(ts.stored).length === 0, JSON.stringify(ts.stored));

    // (4) Lista de tickets: ordenação por coluna com aria-sort, limpar e manter na atualização automática
    await go('/tickets/index');
    const sortInfo = () => page.evaluate(() => ({
        aria: Array.from(document.querySelectorAll('[data-sss-fragment="tickets"] thead th[aria-sort]')).map((t) => t.getAttribute('aria-sort')),
        ids: Array.from(document.querySelectorAll('[data-sss-fragment="tickets"] tbody tr td:first-child[data-sort-value]'))
            .map((td) => Number(td.getAttribute('data-sort-value'))),
        status: (document.querySelector('[data-ref="sortStatus"]') || {}).textContent || '',
        reset: !(document.querySelector('[data-ref="resetSort"]') || { hidden: true }).hidden,
    }));
    const isSorted = (a, dir) => a.every((v, i) => i === 0 || (dir === 'asc' ? a[i - 1] <= v : a[i - 1] >= v));
    let si = await sortInfo();
    const initial = si.ids.slice();
    check('Tickets: todas as colunas começam com aria-sort="none"', si.aria.length >= 9 && si.aria.every((a) => a === 'none') &&
        initial.length >= 2, `${si.aria.length} colunas, ${initial.length} linhas`);
    await page.click('[data-action="sortColumn"][data-sort-col="0"]');
    si = await sortInfo();
    check('Clique em #: crescente, aria-sort="ascending", aviso e Limpar ordenação',
        si.aria[0] === 'ascending' && si.aria.slice(1).every((a) => a === 'none') && isSorted(si.ids, 'asc') &&
        si.status === 'Ordenado por # (crescente).' && si.reset, si.status);
    await page.click('[data-action="sortColumn"][data-sort-col="0"]');
    si = await sortInfo();
    check('Segundo clique: decrescente, aria-sort="descending"', si.aria[0] === 'descending' && isSorted(si.ids, 'desc') &&
        si.status === 'Ordenado por # (decrescente).');
    await page.click('[data-action="sortColumn"][data-sort-col="0"]');
    await page.select('#auto-refresh', '3');
    await sleep(4500);
    si = await sortInfo();
    check('A atualização automática (3 s) troca a tabela e mantém a ordenação', si.aria[0] === 'ascending' && isSorted(si.ids, 'asc'),
        si.aria[0]);
    await snap('Tickets ordenados por # (crescente) com atualização automática');
    await page.select('#auto-refresh', '0');
    await page.click('[data-action="resetSort"]');
    si = await sortInfo();
    check('Limpar ordenação volta à ordem do servidor e a aria-sort="none"',
        si.aria.every((a) => a === 'none') && JSON.stringify(si.ids) === JSON.stringify(initial) && !si.reset);

    // (5) Painel de agentes: atualização a cada 15 s mantendo a lista aberta; falha simulada interrompe e avisa
    await go('/audit/agents');
    await expectText('Painel de agentes com os agentes do DEV, a legenda e a atualização automática', 'agente0001', 'agente0002',
        'Legenda de saúde', 'Atualização automática a cada 15 segundos.');
    await page.$eval('details[data-agent="agente0001"]', (d) => { d.open = true; });
    await sleep(16500);
    check('Após a atualização automática: "Atualizado às ..." e a lista do agente0001 continua aberta',
        await page.$eval('[data-ref="status"]', (e) => /^Atualizado às \d{2}:\d{2}:\d{2}\. /.test(e.textContent)) &&
        await page.$eval('details[data-agent="agente0001"]', (d) => d.open));
    await page.setRequestInterception(true);
    const failLoad = (req) => (req.url().includes('/audit/agents.load') ? req.abort() : req.continue());
    page.on('request', failLoad);
    await sleep(16500);
    await expectText('Falha ao atualizar: o painel para e avisa para recarregar',
        'Atualização automática interrompida. Recarregue a página.',
        'Não foi possível atualizar o painel de agentes. Recarregue a página.');
    await snap('Painel de agentes: falha simulada na atualização');
    page.off('request', failLoad);
    await page.setRequestInterception(false);
    note('Os estados do agente parado, sem sinal e bloqueado (fenced) ficam para as situações do agente (H8).');
};

// CT-47 (H8a da homologação minuciosa): situações do agente sem parar nada. health (plugin do Nagios) OK; um
// ambiente sem agente (aviso na tela e health CRITICAL); um ticket nele espera na Fila sem atendente; o vínculo
// pela tela faz o agente reler e rodar o ticket sem reiniciar. O ambiente HOMOLOG_C47 é reaproveitado entre
// rodadas e fica sem agente e inativo ao final.
const C47_ENV = 'HOMOLOG_C47';

// Roda scripts/health.py (só leitura no banco) e devolve a linha do plugin e o código de saída.
function ct47Health() {
    const py = process.env.SSS_PYTHON || 'python3';
    const cmd = `cd ${shq(APP)} && ${py} -W ignore scripts/health.py --name ${shq(AGENT_ID)} 2>/dev/null; echo "rc=$?"`;
    const out = (REMOTE_HOST ? remoteSh(cmd) : execFileSync('bash', ['-c', cmd])).toString().trim().split('\n');
    const rc = Number((out.pop() || '').replace('rc=', ''));
    return { rc, text: out.join(' ') };
}

CTS['CT-47'] = async () => {
    begin('CT-47', 'Situações do agente (H8a): health, ambiente sem agente, fila sem atendente e vínculo relido sem reiniciar');
    const agent = agentOf('GFPREPROD');
    let envId = null;
    let agentEnvId = null;
    let sid = null;
    let tid = null;
    try {
        // (1) health com o DEV como está: OK, com os agentes saudáveis
        let h = ct47Health();
        check('health: SSS OK (código 0) com os agentes saudáveis', h.rc === 0 && h.text.startsWith('SSS OK'), h.text);

        // (2) Ambiente HOMOLOG_C47 ativo e sem agente
        await login('admin');
        envId = await idFromList(`/admin_environments/index?name=${C47_ENV}`, C47_ENV, '/admin_environments/form/');
        if (!envId) {
            await go('/admin_environments/form');
            await fill('#field-name', C47_ENV);
            await fill('#field-description', 'Ambiente sem agente da homologacao (CT-47)');
            await submit('/admin_environments/save');
            envId = await idFromList(`/admin_environments/index?name=${C47_ENV}`, C47_ENV, '/admin_environments/form/');
        }
        if (envId) {
            await go(`/admin_environments/form/${envId}`);
            if (await clickText('button', 'Reativar')) await confirmModal();
        }
        await go(`/admin_environments/index?name=${C47_ENV}`);
        check(`Ambiente ${C47_ENV} cadastrado e ativo`, !!envId && await has(C47_ENV, 'Ativo'), envId ? '#' + envId : 'ausente');
        agentEnvId = await idFromList(`/admin_agent_envs/index?name=${C47_ENV}`, C47_ENV, '/admin_agent_envs/form/');
        if (agentEnvId) await saveAgentEnvs(agentEnvId, [], '');
        const row = await agentEnvsRow(C47_ENV);
        check('Agentes por Ambiente: "Nenhum agente: o ambiente não roda scripts"',
            row === 'Nenhum agente: o ambiente não roda scripts', row);
        await go(`/admin_agent_envs/form/${agentEnvId}`);
        await expectText('Formulário avisa que os tickets ficam na fila até um agente ser vinculado',
            'Nenhum agente atende este ambiente: os tickets dele ficam na fila até um agente ser vinculado.');
        await snap('Agentes por Ambiente: ambiente sem agente', { full: true });
        h = ct47Health();
        check(`health: CRITICAL (código 2) com "${C47_ENV} ativo sem nenhum agente"`,
            h.rc === 2 && h.text.includes(`ambiente ${C47_ENV} ativo sem nenhum agente`), h.text);

        // (3) Ticket no ambiente sem agente: fica Esperando e aparece na Fila sem atendente
        sid = await diagScript('diag_ct47', path.join(DIAG, 'gerar_saida.sh'), 'Diagnostico do CT-47 (ambiente sem agente)');
        await setHomologation(sid, ['GFPREPROD', C47_ENV]);
        tid = await runDirect(sid, C47_ENV, {});
        await sleep(15000);
        const waiting = await ticketState(tid);
        check(`Ticket #${tid} no ${C47_ENV} continua Esperando (nenhum agente o pega)`, waiting === 'Esperando', waiting);
        await go('/audit/agents');
        await expectText('Painel de agentes: "Fila sem atendente" com o ambiente e o interpretador',
            'Fila sem atendente', 'Há pedidos vencidos sem servidor disponível para o ambiente.', C47_ENV);
        await snap('Painel de agentes: fila sem atendente', { full: true });
        h = ct47Health();
        check(`health: CRITICAL com a fila sem atendente de ${C47_ENV}`,
            h.rc === 2 && h.text.includes('fila sem atendente') && h.text.includes(C47_ENV), h.text);

        // (4) Vínculo pela tela: o agente relê, pega o ticket e não reinicia
        const before = await agentPanelInfo(agent);
        await saveAgentEnvs(agentEnvId, [], agent);
        await expectText(`${agent} vinculado ao ${C47_ENV}`, 'Agentes do ambiente salvos com sucesso.');
        const fim = await waitStatus(tid, ['Deu certo', 'Deu erro'], 150);
        check(`Ticket #${tid} roda depois do vínculo, sem reiniciar o agente: Deu certo`, fim.includes('Deu certo'), fim);
        await go(`/tickets/detail/${tid}`);
        await expectText(`Detalhe do ticket mostra o ${C47_ENV} e o ${agent}`, C47_ENV, agent);
        await snap(`Ticket do ${C47_ENV} concluído depois do vínculo`, { full: true });
        const after = await agentPanelInfo(agent);
        check(`${agent} não reiniciou (mesmo "Iniciado em")`, before && after && before['Iniciado em'] === after['Iniciado em'],
            `${before && before['Iniciado em']} → ${after && after['Iniciado em']}`);
        await go('/audit/agents');
        await expectNoText('A fila sem atendente sumiu do painel', 'Fila sem atendente');
        h = ct47Health();
        check('health volta a SSS OK com o ambiente atendido', h.rc === 0 && h.text.startsWith('SSS OK'), h.text);
    } finally {
        // (5) Limpeza: sem agente, ambiente inativo, script desativado; health OK de novo
        await login('admin');
        if (agentEnvId) await saveAgentEnvs(agentEnvId, [], '');
        if (envId) {
            await go(`/admin_environments/form/${envId}`);
            if (await clickText('button', 'Desativar')) await confirmModal();
        }
        if (sid) check('Script diag_ct47 desativado ao final', await deactivateScript(sid));
        const back = await waitAgentEnvironments(agent, (envs) => !envs.includes(C47_ENV), 90);
        const h = ct47Health();
        check(`Limpeza: ${C47_ENV} sem agente e inativo, ${agent} sem ele e health OK`,
            (await agentEnvsRow(C47_ENV)) !== null && back && !back['Ambientes'].includes(C47_ENV) &&
            h.rc === 0 && h.text.startsWith('SSS OK'), h.text);
    }
};

// CT-48 (H8b da homologação minuciosa): situações disruptivas, fora da ordem padrão. Só com
// SSS_HOMOLOG_DISRUPTIVE=1 e só no DEV local (decisão H-1). (A) Para o agente do CLONE1 de propósito (pausa no
// keepalive + sss-stop): painel Offline, AGENT_STOP e health; a regra que vence é desdobrada pelo outro agente e
// o ticket espera na Fila sem atendente. (B) Para todos os agentes: a regra que vence fica atrasada na Agenda.
// Na volta (pausa retirada, keepalive), AGENT_START, o ticket que esperava roda e a regra atrasada roda uma vez
// (misfire RUN_ONCE). O finally sempre devolve os agentes ao ar.
function ct48Sh(cmd) {
    return execFileSync('bash', ['-c', `cd ${shq(APP)} && ${cmd} 2>&1; echo "rc=$?"`]).toString().trim();
}

function ct48Pid(agentName) {
    const out = ct48Sh(`pgrep -f ${shq('scripts/run_scheduler.py --name ' + agentName + '$')} || true`);
    return out.split('\n').filter((l) => /^\d+$/.test(l.trim()))[0] || null;
}

async function ct48WaitPid(agentName, wantRunning, timeoutS) {
    const until = Date.now() + timeoutS * 1000;
    while (Date.now() < until) {
        if (!!ct48Pid(agentName) === wantRunning) return true;
        await sleep(2000);
    }
    return false;
}

// Para um agente de propósito: pausa no keepalive e sss-stop; devolve se o processo saiu.
async function ct48Stop(agentName) {
    const pause = ct48Sh(`bin/sss-keepalive.sh --pause ${agentName}`);
    const stop = ct48Sh(`bin/sss-stop.sh ${agentName}`);
    return pause.includes(`pausa: ${agentName}`) && stop.endsWith('rc=0') && ct48WaitPid(agentName, false, 120);
}

// Regra Única para daqui a `minutes` minutos; devolve [nome, horário ISO local].
async function ct48Rule(sid, env, suffix, minutes) {
    const name = `${STAMP}_C48_${suffix}`;
    const when = localIso(minutes);
    await go(`/schedules/form?script_id=${sid}&environment=${env}`);
    await fillRule({ type: 'ONCE', start: when }, name);
    await saveRule();
    return [name, when, await ruleIdByName(name)];
}

// A Agenda trunca o agora nos minutos: a regra só conta como atrasada a partir do minuto seguinte ao horário.
async function ct48WaitPast(when) {
    const due = new Date(when + ':00').getTime() + 75000;
    if (Date.now() < due) await sleep(due - Date.now());
}

CTS['CT-48'] = async () => {
    begin('CT-48', 'Situações disruptivas (H8b): parada controlada dos agentes, pausa no keepalive, AGENT_STOP/AGENT_START, fila sem atendente e regra atrasada');
    if (process.env.SSS_HOMOLOG_DISRUPTIVE !== '1' || REMOTE_HOST) {
        note('Caso disruptivo pulado: só roda no DEV local com SSS_HOMOLOG_DISRUPTIVE=1 (decisão H-1).');
        return;
    }
    const env = 'CLONE1';
    const agent = agentOf(env);
    const agents = Array.from(new Set(Object.values(AGENT_BY_ENV).concat([AGENT_ID]))).sort();
    const others = agents.filter((a) => a !== agent);
    let sid = null;
    try {
        await login('admin');
        const before = {};
        for (const a of agents) before[a] = await agentPanelInfo(a);
        check(`Agentes no ar antes das paradas: ${agents.join(', ')}`, agents.every((a) => !!ct48Pid(a) && !!before[a]));
        sid = await diagScript('diag_ct48', path.join(DIAG, 'gerar_saida.sh'), 'Diagnostico do CT-48 (situacoes disruptivas)');
        await setHomologation(sid, ['GFPREPROD', env]);
        const ticketIds = async () => {
            await go(`/tickets/index?script=${sid}`);
            return page.$$eval('[data-sss-fragment="tickets"] tbody td:first-child[data-sort-value]', (tds) => tds.map((t) => t.getAttribute('data-sort-value')));
        };
        const idsBefore = await ticketIds();

        // (A) Só o agente do CLONE1 parado
        const [ruleA, whenA, idA] = await ct48Rule(sid, env, 'FILA', 2);
        check(`Regra Única ${ruleA} gravada para ${whenA.replace('T', ' ')}`, !!idA, idA ? '#' + idA : 'ausente');
        check(`Parada controlada de ${agent} (pausa no keepalive + sss-stop)`, await ct48Stop(agent));
        ct48Sh(`bin/sss-keepalive.sh ${agent}`);
        await sleep(5000);
        check('Com a pausa, o keepalive não religa o agente', !ct48Pid(agent));
        await go('/audit/agents');
        await expectText(`Painel de agentes: ${agent} Offline`, agent, 'Offline');
        await snap(`Painel de agentes: ${agent} parado de propósito`, { selector: `article[aria-labelledby="agent-${agent}"]` });
        await go('/audit/index?action=AGENT_STOP');
        await expectText('Auditoria registra AGENT_STOP (Agente parado)', 'Agente parado', agent);
        let h = ct47Health();
        check(`health: CRITICAL com ${env} sem agente saudável`, h.rc === 2 && h.text.includes(`ambiente ${env} ativo sem nenhum agente`), h.text);
        await ct48WaitPast(whenA);
        let ticketA = null;
        for (let i = 0; i < 20 && !ticketA; i++) {
            ticketA = (await ticketIds()).filter((t) => !idsBefore.includes(t))[0] || null;
            if (!ticketA) await sleep(3000);
        }
        check(`Outro agente (${others.join(', ')}) desdobra a regra: ticket criado no horário`, !!ticketA, ticketA ? '#' + ticketA : 'nenhum');
        const stA = ticketA ? await ticketState(ticketA) : '';
        check(`Ticket #${ticketA} fica Esperando (o ${env} está sem agente)`, stA === 'Esperando', stA);
        await go('/audit/agents');
        await expectText('Painel de agentes: Fila sem atendente com o CLONE1', 'Fila sem atendente', env);
        await snap('Painel de agentes: fila sem atendente com o agente parado', { full: true });

        // (B) Todos os agentes parados: a regra que vence fica atrasada na Agenda
        const [ruleB, whenB, idB] = await ct48Rule(sid, env, 'ATRASADA', 2);
        check(`Regra Única ${ruleB} gravada para ${whenB.replace('T', ' ')}`, !!idB, idB ? '#' + idB : 'ausente');
        for (const a of others) check(`Parada controlada de ${a}`, await ct48Stop(a));
        h = ct47Health();
        check('health: CRITICAL sem nenhum agente saudável', h.rc === 2 && h.text.includes('healthy_agents=0'), h.text);
        await ct48WaitPast(whenB);
        await go('/schedules/agenda');
        await expectText('Agenda: regra atrasada com a frase da política RUN_ONCE', ruleB,
            `deveria ter rodado às ${whenB.slice(11, 16)}; vai rodar assim que o servidor puder.`);
        await snap('Agenda: regra atrasada com todos os agentes parados', { full: true });

        // (C) Volta: pausa retirada e keepalive; AGENT_START, o ticket da fila roda e a atrasada roda uma vez
        for (const a of agents) {
            ct48Sh(`bin/sss-keepalive.sh --resume ${a}`);
            ct48Sh(`bin/sss-keepalive.sh ${a}`);
        }
        for (const a of agents) check(`O keepalive religa ${a}`, await ct48WaitPid(a, true, 60), 'pid ' + ct48Pid(a));
        const after = await waitAgentEnvironments(agent, (envs) => envs.includes(env), 120);
        check(`${agent} volta ao painel com ${env} e novo "Iniciado em"`,
            after && before[agent] && after['Iniciado em'] !== before[agent]['Iniciado em'], after && after['Iniciado em']);
        await go('/audit/index?action=AGENT_START');
        await expectText('Auditoria registra AGENT_START (Agente iniciado)', 'Agente iniciado', agent);
        if (ticketA) {
            const fimA = await waitStatus(ticketA, ['Deu certo', 'Deu erro'], 150);
            check(`Ticket #${ticketA}, que esperava na fila, roda com o agente de volta: Deu certo`, fimA.includes('Deu certo'), fimA);
        }
        let row = '';
        for (let i = 0; i < 40; i++) {
            await go(`/schedules/index?name=${encodeURIComponent(ruleB)}`);
            row = await scheduleRow(ruleB);
            if (/Concluíd/i.test(row)) break;
            await sleep(3000);
        }
        check('A regra atrasada roda com os agentes de volta e fica concluída', /Concluíd/i.test(row), row.replace(/\s+/g, ' '));
        const tidsB = (await ticketIds()).filter((t) => !idsBefore.includes(t) && t !== ticketA);
        check('Exatamente um ticket da regra atrasada (RUN_ONCE coalesce a execução perdida)', tidsB.length === 1, tidsB.join(','));
        if (tidsB.length) {
            const fimB = await waitStatus(tidsB[0], ['Deu certo', 'Deu erro'], 150);
            check(`Ticket #${tidsB[0]} da regra atrasada: Deu certo`, fimB.includes('Deu certo'), fimB);
        }
        h = ct47Health();
        check('health volta a SSS OK', h.rc === 0 && h.text.startsWith('SSS OK'), h.text);
    } finally {
        // (D) Os agentes sempre voltam ao ar, sem pausa; script desativado
        for (const a of agents) {
            ct48Sh(`bin/sss-keepalive.sh --resume ${a}`);
            if (!ct48Pid(a)) ct48Sh(`bin/sss-keepalive.sh ${a}`);
        }
        let up = true;
        for (const a of agents) up = (await ct48WaitPid(a, true, 60)) && up;
        if (sid) await deactivateScript(sid);
        check(`Fim: ${agents.join(', ')} no ar e sem pausa no keepalive`,
            up && agents.every((a) => !dfs.existsSync(path.join(APP, 'var', a, 'keepalive.pause'))));
    }
};

// CT-49: Entradas de Scripts (SCRIPT_INPUT_ACCESS, inputs/*, <input_base_dir>/script_<id>/ e SSS_SCRIPT_INPUT_DIR).
// Valida RBAC (403 sem funcionalidade), atalho na edicao do script, explorador POSIX (Nova Pasta, limite 20 niveis,
// envio atomico, protecao contra sobrescrita, substituicao modal, download individual/.zip, bloqueio de traversal e
// symlink), escopo de perfil (404 para script fora do perfil ou inativo), execucao real no agente lendo
// SSS_SCRIPT_INPUT_DIR no sss_context.env (sem SSS_INPUT_DIR), exclusao modal e auditoria SCRIPT_INPUT_*.
CTS['CT-49'] = async () => {
    begin('CT-49', 'Entradas de Scripts (SCRIPT_INPUT_ACCESS): explorador POSIX em script_<id>/, escopo 404, SSS_SCRIPT_INPUT_DIR e auditoria');
    const folder = `lote_ct49_${RUN}`;
    const name = 'insumo_ct49.csv';
    const agentFile = 'entrada_agente.txt';
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'sss_ct49_'));
    const localCsv = path.join(tmpDir, name);
    const localAgent = path.join(tmpDir, agentFile);
    fs.writeFileSync(localCsv, 'chave;valor\n1;v1_ct49\n');
    fs.writeFileSync(localAgent, 'CONTEUDO_ENTRADA_CT49_OK\n');
    const symTarget = path.join(SHARED_BASE, `homolog_ct49_sym_${STAMP.toLowerCase()}.txt`);
    let prf = null;
    let sid = null;
    let dirDisk = null;
    let symPath = null;
    let grantedRestrito = false;

    try {
        // (1) RBAC: sem SCRIPT_INPUT_ACCESS, 403 e sem item no menu Operacao
        for (const user of ['op.prod', 'consulta', USR_RESTRITO]) {
            await login(user);
            const st403 = await go('/inputs/index');
            check(`${user} sem SCRIPT_INPUT_ACCESS: 403 em /inputs/index`, st403 === 403, 'status ' + st403);
            await go('/default/index');
            await expectNoTextCI(`${user} sem o item Entradas de Scripts no menu`, 'Entradas de Scripts');
        }

        // (2) Admin: menu Operacao, cadastro de diag_ct49 e atalho "Entradas do script"
        await login('admin');
        prf = await restritoProfileId();
        await go('/default/index');
        await expectTextCI('admin vê o item Entradas de Scripts no menu Operação', 'Entradas de Scripts');
        sid = await diagScript('diag_ct49', path.join(DIAG, 'entrada_script.sh'),
            'Diagnostico Entradas de Scripts: valida SSS_SCRIPT_INPUT_DIR via sss_context.env');
        dirDisk = path.join(INPUT_BASE, `script_${sid}`);
        check(`Pasta exclusiva script_${sid} criada no disco (0750) ao salvar diag_ct49`,
            dfs.existsSync(dirDisk) && (dfs.statSync(dirDisk).mode & 0o777) === 0o750, dirDisk.replace(APP, ''));
        await go('/admin_upload_dirs/index?code=SSS_ENTRADA_DIAG_CT49');
        await expectNoText('diag_ct49 não cria diretório automático SSS_ENTRADA_DIAG_CT49 em tbsss_upload_dirs',
            'SSS_ENTRADA_DIAG_CT49');

        await go(`/admin_scripts/form/${sid}`);
        await expectText('Edição de diag_ct49 exibe #id, pasta script_<id> e botão Entradas do script',
            `#${sid}`, `script_${sid}`, 'Entradas do script');
        await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
            page.click('a[href*="/inputs/index?script_id="]')]);
        await expectText('Atalho abre Entradas de Scripts já no script selecionado com SSS_SCRIPT_INPUT_DIR',
            'Entradas de Scripts', `#${sid} — diag_ct49`, 'SSS_SCRIPT_INPUT_DIR', `script_${sid}`);
        await snap('Entradas de Scripts: pasta inicial do script diag_ct49', { full: true });

        // (3) Nova Pasta, breadcrumb, upload atomico, protecao de sobrescrita e substituicao modal
        await page.click('[data-action="open-mkdir"]');
        await sleep(400);
        await fill('#inputs-mkdir-name', folder);
        await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
            page.click('form[action*="/inputs/mkdir"] button[type="submit"]')]);
        await expectText('Subpasta criada em Entradas de Scripts', `Pasta '${folder}' criada com sucesso.`, folder);
        check('Subpasta física criada com permissão 0750',
            dfs.existsSync(path.join(dirDisk, folder)) && (dfs.statSync(path.join(dirDisk, folder)).mode & 0o777) === 0o750);

        await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
            page.click(`a[href*="/inputs/index?"][href*="subpath=${encodeURIComponent(folder)}"]`)]);
        await expectText('Navegação na subpasta com Breadcrumb e Subir um nível', `script_${sid}`, folder, 'Subir um nível');

        const sendInputFile = async (localPath, replace) => {
            const inp = await page.$('#script-input-file');
            await inp.uploadFile(localPath);
            await page.$eval('#script-input-replace', (cb, val) => { cb.checked = val; }, replace);
            if (!replace) {
                await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
                    page.click('[data-ref="uploadSubmit"]')]);
                return;
            }
            await page.click('[data-ref="uploadSubmit"]');
            await sleep(400);
            await expectText('Modal de confirmação de sobrescrita exibido em Entradas de Scripts', 'Confirmar sobrescrita');
            await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
                page.click('[data-action="confirm-replace"]')]);
        };

        const diskCsv = path.join(dirDisk, folder, name);
        if (dfs.existsSync(diskCsv)) dfs.rmSync(diskCsv);
        await sendInputFile(localCsv, false);
        await expectText('Arquivo de entrada enviado com sucesso', `Arquivo '${name}' enviado com sucesso`);
        check('Arquivo gravado atomicamente (0640) sem sobras .sss_upload_tmp.*',
            dfs.existsSync(diskCsv) && (dfs.statSync(diskCsv).mode & 0o777) === 0o640 &&
            dfs.readFileSync(diskCsv).equals(fs.readFileSync(localCsv)) &&
            dfs.readdirSync(path.dirname(diskCsv)).every((n) => !n.startsWith('.sss_upload_tmp.')),
            diskCsv.replace(APP, ''));
        await snap('Entradas de Scripts: arquivo listado na subpasta', { full: true });

        await sendInputFile(localCsv, false);
        await expectText('Mesmo nome sem marcar substituir: recusado com explicação', 'já existe nesta pasta');
        fs.writeFileSync(localCsv, 'chave;valor\n2;v2_ct49_substituido\n');
        await sendInputFile(localCsv, true);
        await expectText('Arquivo de entrada substituído atomicamente após confirmação modal',
            `Arquivo '${name}' substituído com sucesso`);
        check('Conteúdo atualizado no disco após substituição',
            dfs.readFileSync(diskCsv).equals(fs.readFileSync(localCsv)));

        // (4) Download individual, download .zip, bloqueio de traversal e symlink
        const f = await fetchInfo(`/inputs/download?script_id=${sid}&subpath=${encodeURIComponent(folder)}&name=${encodeURIComponent(name)}`);
        check('Download individual: 200, conteúdo v2 e nosniff',
            f.status === 200 && f.text.includes('2;v2_ct49_substituido') && f.len === fs.statSync(localCsv).size &&
            f.nosniff === 'nosniff', `${f.status} ${f.len} bytes`);
        const z = await fetchInfo(`/inputs/download_zip?script_id=${sid}&subpath=${encodeURIComponent(folder)}`);
        check('Download .zip da subpasta: 200, application/zip, começa com PK',
            z.status === 200 && z.ct === 'application/zip' && z.head[0] === 0x50 && z.head[1] === 0x4b,
            `${z.status} ${z.len} bytes`);
        const trav = await fetchInfo(`/inputs/download?script_id=${sid}&subpath=${encodeURIComponent('../etc')}&name=passwd`);
        check('Path traversal bloqueado (400/404)', trav.status === 400 || trav.status === 404, 'status ' + trav.status);

        dfs.writeFileSync(symTarget, 'alvo-symlink-proibido-ct49\n');
        symPath = path.join(dirDisk, folder, 'link_bloq.txt');
        if (dfs.lstatExistsSync(symPath)) dfs.rmSync(symPath);
        dfs.symlinkSync(symTarget, symPath);
        await go(`/inputs/index?script_id=${sid}&subpath=${encodeURIComponent(folder)}`);
        await expectNoText('Symlink ocultado na listagem de Entradas de Scripts', 'link_bloq.txt');
        const symDl = await fetchInfo(`/inputs/download?script_id=${sid}&subpath=${encodeURIComponent(folder)}&name=link_bloq.txt`);
        check('Download de symlink bloqueado em Entradas de Scripts (400/404)',
            symDl.status === 400 || symDl.status === 404, 'status ' + symDl.status);
        dfs.rmSync(symPath);
        symPath = null;
        dfs.rmSync(symTarget);

        // (5) Limite de 20 niveis de subpastas
        const levels = Array.from({ length: 20 }, (_, i) => `p${String(i + 1).padStart(2, '0')}`);
        const deep = levels.join('/');
        dfs.rmRfSync(path.join(dirDisk, levels[0]));
        await go(`/inputs/index?script_id=${sid}`);
        for (let i = 0; i < levels.length; i++) {
            await browserPost('/inputs/mkdir', 'valid', {
                script_id: String(sid), subpath: levels.slice(0, i).join('/'), folder_name: levels[i],
            });
        }
        check('Entradas de Scripts: 20 níveis criados pela rota Nova Pasta', dfs.existsSync(path.join(dirDisk, ...levels)));
        await go(`/inputs/index?script_id=${sid}&subpath=${encodeURIComponent(deep)}`);
        await expectText('Entradas de Scripts: nível 20 abre com breadcrumb e Subir um nível', 'p19', 'p20', 'Subir um nível');
        await browserPost('/inputs/mkdir', 'valid', { script_id: String(sid), subpath: deep, folder_name: 'p21' });
        await go(`/inputs/index?script_id=${sid}&subpath=${encodeURIComponent(deep)}`);
        await expectText('Entradas de Scripts: Nova Pasta no nível 20 recusada', C45_DEEP_MSG);
        check('Pasta do nível 21 não foi criada no disco', !dfs.existsSync(path.join(dirDisk, ...levels, 'p21')));
        dfs.rmRfSync(path.join(dirDisk, levels[0]));

        // (6) Envio na raiz + execucao real no agente validando SSS_SCRIPT_INPUT_DIR em sss_context.env
        await go(`/inputs/index?script_id=${sid}`);
        const diskAgent = path.join(dirDisk, agentFile);
        if (dfs.existsSync(diskAgent)) dfs.rmSync(diskAgent);
        await sendInputFile(localAgent, false);
        await expectText('Arquivo de entrada na raiz enviado para consumo pelo agente',
            `Arquivo '${agentFile}' enviado com sucesso`);
        const tid = await runDirect(sid, 'GFPREPROD', {});
        state.tickets.ct49 = tid;
        saveState();
        const fim = await waitStatus(tid, ['Deu certo', 'Deu erro'], 120);
        await sleep(2500);
        await go(`/tickets/detail/${tid}`);
        check(`Ticket #${tid} (diag_ct49) executado com sucesso`, fim.includes('Deu certo'), fim);
        await expectText('Log do ticket confirma SSS_SCRIPT_INPUT_DIR, ausência de SSS_INPUT_DIR e leitura do arquivo enviado',
            `SSS_SCRIPT_INPUT_DIR=`, `script_${sid}`, 'LEGADO_SSS_INPUT_DIR=ausente',
            agentFile, 'CONTEUDO_ENTRADA_CT49_OK');
        await snap('Log do ticket lendo SSS_SCRIPT_INPUT_DIR e entrada_agente.txt', { full: true });
        const ctxPath = path.join(APP, 'var', agentOf('GFPREPROD'), 'works', `ticket_${tid}`, 'sss_context.env');
        const ctxText = dfs.existsSync(ctxPath) ? dfs.readFileSync(ctxPath, 'utf8') : '';
        check('sss_context.env no disco contém SSS_SCRIPT_INPUT_DIR e não define SSS_INPUT_DIR',
            ctxText.includes(`SSS_SCRIPT_INPUT_DIR=`) && ctxText.includes(`script_${sid}`) && !ctxText.includes('SSS_INPUT_DIR='),
            ctxPath.replace(APP, ''));

        // (7) Escopo por perfil: HOMOLOG_RESTRITO com SCRIPT_INPUT_ACCESS ve seus scripts e recebe 404 fora do perfil
        if (prf) {
            await setMatrix(prf, { funcs: RESTRITO_FUNCS.concat(['SCRIPT_INPUT_ACCESS']) });
            grantedRestrito = true;
            await login(USR_RESTRITO);
            const stOwn = await go('/inputs/index');
            check(`${USR_RESTRITO} com SCRIPT_INPUT_ACCESS abre Entradas de Scripts (200)`, stOwn === 200, 'status ' + stOwn);
            const stOut = await go(`/inputs/index?script_id=${sid}`);
            check(`${USR_RESTRITO} recebe 404 para script fora do seu perfil (diag_ct49)`, stOut === 404, 'status ' + stOut);
            await login('admin');
            await setMatrix(prf, { funcs: RESTRITO_FUNCS });
            grantedRestrito = false;
            check(`Matriz do ${PRF_RESTRITO} restaurada sem SCRIPT_INPUT_ACCESS`,
                sameSet(await matrixChecked(prf, 'funcs'), RESTRITO_FUNCS));
        }

        // (8) Exclusao modal pela tela, 404 apos desativar o script e auditoria SCRIPT_INPUT_*
        await login('admin');
        await go(`/inputs/index?script_id=${sid}`);
        await page.click(`button[data-action="open-delete"][data-name="${agentFile}"]`);
        await sleep(400);
        await expectText('Modal Confirmar exclusão aberto em Entradas de Scripts', 'Confirmar exclusão', agentFile);
        await snap('Entradas de Scripts: confirmação modal de exclusão');
        await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
            page.click('form[action*="/inputs/delete"] button[type="submit"]')]);
        check('Arquivo excluído do disco pela tela', !dfs.existsSync(diskAgent));

        await page.click(`button[data-action="open-delete"][data-name="${folder}"]`);
        await sleep(400);
        await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle0' }),
            page.click('form[action*="/inputs/delete"] button[type="submit"]')]);
        check('Subpasta excluída do disco pela tela', !dfs.existsSync(path.join(dirDisk, folder)));

        check('Script diag_ct49 desativado ao final', await deactivateScript(sid));
        const stInact = await go(`/inputs/index?script_id=${sid}`);
        check('Script inativo responde 404 em Entradas de Scripts', stInact === 404, 'status ' + stInact);
        sid = null;

        for (const [act, lbl] of [
            ['SCRIPT_INPUT_MKDIR', 'Criação de pasta de entrada'],
            ['SCRIPT_INPUT_UPLOAD', 'Envio de arquivo de entrada'],
            ['SCRIPT_INPUT_DOWNLOAD', 'Download de arquivo de entrada'],
            ['SCRIPT_INPUT_DELETE', 'Exclusão de arquivo de entrada'],
        ]) {
            await go(`/audit/index?action=${act}`);
            await expectText(`Auditoria registra ${act} (${lbl})`, lbl, 'diag_ct49');
        }
        await go('/audit/index?action=SCRIPT_INPUT_UPLOAD');
        await page.$$eval('td.sss-audit-detail details', (ds) => ds.forEach((d) => { d.open = true; }));
        await snap('Auditoria: operações de Entradas de Scripts (SCRIPT_INPUT_*)', { full: true });
        note('O módulo Entradas de Scripts opera 100% em disco sob <input_base_dir>/script_<id>/ (SCRIPT_INPUT_ACCESS, 21ª funcionalidade), independente de tbsss_upload_dirs, com escopo de perfil (404), bloqueio de symlinks, limite de 20 níveis, envio atômico, auditoria SCRIPT_INPUT_* em tbsss_scripts e exportação de SSS_SCRIPT_INPUT_DIR no sss_context.env.');
    } finally {
        if (symPath && dfs.lstatExistsSync(symPath)) dfs.rmSync(symPath);
        if (dfs.existsSync(symTarget)) dfs.rmSync(symTarget);
        if (grantedRestrito && prf) {
            await login('admin');
            await setMatrix(prf, { funcs: RESTRITO_FUNCS });
        }
        if (sid) await deactivateScript(sid);
        if (dirDisk && dfs.existsSync(dirDisk)) {
            for (const entry of dfs.readdirSync(dirDisk)) dfs.rmRfSync(path.join(dirDisk, entry));
        }
        fs.rmSync(tmpDir, { recursive: true, force: true });
    }
};

const ORDER = ['PREPARO', 'CT-01', 'CT-02', 'CT-03', 'MASSA', 'CT-04', 'CT-05', 'CT-06', 'CT-07', 'CT-08', 'CT-09', 'CT-10',
    'CT-11', 'CT-12', 'CT-13', 'CT-14', 'CT-15', 'CT-16', 'CT-17', 'CT-18', 'CT-19', 'CT-20', 'CT-21', 'CT-22',
    'CT-23', 'CT-24', 'CT-25', 'CT-26', 'CT-27', 'CT-28', 'CT-29', 'CT-30', 'CT-31', 'CT-32', 'CT-33',
    'CT-34', 'CT-35', 'CT-36', 'CT-37', 'CT-38', 'CT-39', 'CT-40', 'CT-41', 'CT-42', 'CT-43', 'CT-44', 'CT-45', 'CT-46', 'CT-47', 'CT-49', 'ENCERRAMENTO'];

module.exports = { CTS };

// ---------------------------------------------------------------------------------------------
async function main() {
    const wanted = process.argv.slice(2);
    browser = await puppeteer.launch({
        executablePath: CHROME, headless: true,
        args: ['--no-sandbox', '--disable-setuid-sandbox', '--disable-gpu', '--window-size=1280,900'],
        defaultViewport: { width: 1280, height: 900 },
    });
    page = await browser.newPage();
    page.setDefaultNavigationTimeout(60000);
    await setViewport('desktop');
    const ids = wanted.length ? wanted : ORDER;
    try {
        for (const id of ids) {
            if (!CTS[id]) { console.error('CT desconhecido: ' + id); continue; }
            try {
                await CTS[id]();
            } catch (err) {
                if (ct === id) check('Execução do roteiro sem erro', false, err && err.stack ? err.stack.split('\n').slice(0, 3).join(' ') : err);
                console.error(err);
            } finally {
                if (results[id]) results[id].finished_at = new Date().toISOString();
                saveResults();
                saveState();
            }
        }
    } finally {
        await browser.close();
    }
}

if (require.main === module) {
    main();
}
