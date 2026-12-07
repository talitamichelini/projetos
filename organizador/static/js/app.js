
// ===== Funções auxiliares =====
const $app = document.getElementById("app");

let contas = [];
let profissionais = [];
let tarefas = [];
let adminAtual = { nome: "", principal: true };
let configUpload = { limite_mb: 15, extensoes: [] };

const escapar = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[c]);

const tamanhoBR = (bytes) =>
  bytes >= 1048576
    ? (bytes / 1048576).toFixed(1).replace(".", ",") + " MB"
    : Math.max(1, Math.round(bytes / 1024)) + " KB";

async function buscarTarefas() {
  const resposta = await fetch("/api/tarefas");

  if (!resposta.ok) {
    throw new Error("Não foi possível buscar as tarefas.");
  }

  const dados = await resposta.json();

  return dados.tarefas.map((t) => ({
    ...t,
    id: Number(t.id),
    contaId: Number(t.conta_id),
    profId: Number(t.profissional_id),
    servicoId: Number(t.servico_id),
    prazo: new Date(String(t.prazo).replace(" ", "T")),
    obs: t.observacao || "",
    servico: t.servico_nome || "",
    status: t.status || "andamento",
    totalAnexos: Number(t.total_anexos) || 0,
    pendentes: Number(t.anexos_pendentes) || 0
  }));
}

async function carregarDadosReais() {
  const [resContas, resProfissionais, resTarefas, resSessao] =
    await Promise.all([
      fetch("/api/contas"),
      fetch("/api/profissionais"),
      fetch("/api/tarefas"),
      fetch("/api/admin/sessao")
    ]);

  if (!resContas.ok || !resProfissionais.ok || !resTarefas.ok || !resSessao.ok) {
    throw new Error("Não foi possível carregar os dados do sistema.");
  }

  const [dadosContas, dadosProfissionais, dadosTarefas, dadosSessao] =
    await Promise.all([
      resContas.json(),
      resProfissionais.json(),
      resTarefas.json(),
      resSessao.json()
    ]);

  adminAtual = dadosSessao;
  configUpload = {
    limite_mb: dadosSessao.limite_mb,
    extensoes: dadosSessao.extensoes
  };

  contas = dadosContas.contas.map((c) => ({
    ...c,
    id: Number(c.id)
  }));

  profissionais = dadosProfissionais.profissionais.map((p) => ({
    ...p,
    id: Number(p.id)
  }));

  tarefas = dadosTarefas.tarefas.map((t) => ({
    ...t,
    id: Number(t.id),
    contaId: Number(t.conta_id),
    profId: Number(t.profissional_id),
    servicoId: Number(t.servico_id),
    prazo: new Date(String(t.prazo).replace(" ", "T")),
    obs: t.observacao || "",
    servico: t.servico_nome || "",
    status: t.status || "andamento",
    totalAnexos: Number(t.total_anexos) || 0,
    pendentes: Number(t.anexos_pendentes) || 0
  }));
}

async function buscarContas() {
  const resposta = await fetch("/api/contas");

  if (!resposta.ok) {
    throw new Error("Não foi possível buscar as contas.");
  }

  const dados = await resposta.json();
  return dados.contas;
}

async function buscarProfissionais() {
  const resposta = await fetch("/api/profissionais");

  if (!resposta.ok) {
    throw new Error("Não foi possível buscar os profissionais.");
  }

  const dados = await resposta.json();
  return dados.profissionais;
}

const porId = (lista, id) => lista.find((i) => i.id === Number(id));

// Status exibido: "atrasado" é calculado automaticamente pelo prazo.
function statusDe(t) {
  if (t.status === "concluido") return "concluido";
  return t.prazo < new Date() ? "atrasado" : "andamento";
}

const estaAtrasada = (t) => t.status !== "concluido" && t.prazo < new Date();
const precisaAtencao = (t) => statusDe(t) === "atrasado";

const ROTULOS = {
  concluido: "Concluído",
  andamento: "Em andamento",
  atrasado: "Atrasado"
};

const selo = (t) =>
  `<span class="selo ${statusDe(t)}">${ROTULOS[statusDe(t)]}</span>`;

const dataBR = (d) =>
  d.toLocaleDateString("pt-BR", {
    day: "2-digit",
    month: "short"
  }) +
  " às " +
  d.toLocaleTimeString("pt-BR", {
    hour: "2-digit",
    minute: "2-digit"
  });

const prazoHtml = (t) =>
  `<span class="${estaAtrasada(t) ? "prazo-atraso" : ""}">${dataBR(t.prazo)}</span>`;

const paraInput = (d) =>
  new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

function avisar(msg) {
  const el = document.getElementById("aviso");
  el.textContent = msg;
  el.classList.add("visivel");
  setTimeout(() => el.classList.remove("visivel"), 3200);
}

const NAO_CONECTADO =
  "Protótipo: esta ação ainda não está conectada a um banco de dados.";

// Linha de tarefa (reutilizada em várias telas)
function linhaTarefa(t, mostrarConta) {
  const conta = porId(contas, t.contaId).nome;
  const prof = porId(profissionais, t.profId).nome;

  return `<a class="linha ${precisaAtencao(t) ? "destaque" : ""}" href="#/tarefa/${t.id}">
    <span class="nome">${t.titulo}${t.totalAnexos ? ` <span class="clipe" title="${t.totalAnexos} arquivo(s)">📎 ${t.totalAnexos}</span>` : ""}${t.pendentes ? ` <span class="selo aguardando">${t.pendentes} para aprovar</span>` : ""}</span>
    <span>${selo(t)}</span>
    <span class="suave">${mostrarConta ? conta + " · " : ""}${prof}</span>
    <span class="suave">${prazoHtml(t)}</span>
  </a>`;
}

// ===== Filtro por status (Painel) =====
let filtroStatus = "todas";

const FILTROS = [
  ["todas", "Todas"],
  ["andamento", "Em andamento"],
  ["concluido", "Concluídas"],
  ["atrasado", "Atrasadas"]
];

const areaDe = (t) =>
  t.servico || porId(profissionais, t.profId).area;

const areasEm = (lista) => {
  const ordem = (a) => (AREAS.includes(a) ? AREAS.indexOf(a) : 99);

  return [...new Set(lista.map(areaDe))]
    .sort((a, b) => ordem(a) - ordem(b) || a.localeCompare(b));
};

function chipsStatus() {
  return FILTROS.map(([k, nome]) => {
    const n = tarefas.filter(
      (t) => k === "todas" || statusDe(t) === k
    ).length;

    return `<button class="chip ${filtroStatus === k ? "ativo" : ""}" data-status="${k}">${nome} (${n})</button>`;
  }).join("");
}

function corpoPainel() {
  const peso = { atrasado: 0, andamento: 1, concluido: 2 };

  const grupos = contas.map((c) => ({
    c,
    ts: tarefas
      .filter(
  (t) =>
    t.contaId === c.id &&
    (!filtroProfPainel || Number(t.profId) === Number(filtroProfPainel)) &&
    (filtroStatus === "todas" || statusDe(t) === filtroStatus)
)
      .sort(
        (a, b) =>
          peso[statusDe(a)] - peso[statusDe(b)] ||
          a.prazo - b.prazo
      )
  })).filter((g) => g.ts.length);

  if (!grupos.length) {
    return '<p class="vazio">Nenhuma tarefa com este status.</p>';
  }

  return grupos.map((g) => `
    <h3 class="grupo">
      <a href="#/conta/${g.c.id}">${g.c.nome}</a>
      <span class="suave">· ${g.ts.length}</span>
    </h3>
    <div class="lista">
      ${g.ts.map((t) => linhaTarefa(t, false)).join("")}
    </div>
  `).join("");
}

// ===== Tela 1: Painel =====
function telaPainel() {
  const pend = tarefas.filter((t) => t.status !== "concluido").length;
  const conc = tarefas.filter((t) => t.status === "concluido").length;
  const atras = tarefas.filter(estaAtrasada).length;

  return `
    <div class="topo">
      <div>
        <h1>Olá, ${escapar(adminAtual.nome)}</h1>
        <p class="suave">Visão geral de todas as contas</p>
      </div>
      <a class="btn" href="#/nova-tarefa">Cadastrar tarefa</a>
    </div>

    <div class="resumo">
      <a class="card" href="#/contas">
        <span class="suave">Contas</span>
        <div class="numero">${contas.filter(c => c.ativo !== 0).length}</div>
      </a>
      <div class="card">
        <span class="suave">Entregas pendentes</span>
        <div class="numero amarelo">${pend}</div>
      </div>
      <div class="card">
        <span class="suave">Concluídas</span>
        <div class="numero v">${conc}</div>
      </div>
      <div class="card">
        <span class="suave">Atrasadas</span>
        <div class="numero r">${atras}</div>
      </div>
      <div class="card">
        <span class="suave">Aguardando aprovação</span>
        <div class="numero amarelo">${tarefas.reduce((s, t) => s + t.pendentes, 0)}</div>
      </div>
    </div>

    <h2>Tarefas por conta</h2>

    <div class="campo-filtro">
      <label for="filtro-prof-painel">Filtrar por profissional</label>
      <select id="filtro-prof-painel">
        <option value="0">Todos os profissionais</option>
        ${profissionais
          .filter((p) => Number(p.ativo) !== 0)
          .map((p) => `
            <option value="${p.id}" ${Number(filtroProfPainel) === Number(p.id) ? "selected" : ""}>
              ${p.nome}
            </option>
          `).join("")}
      </select>
    </div>
    
    </div>

    <div class="filtros">${chipsStatus()}</div>
    ${corpoPainel()}

    <p style="margin-top:20px">
      <a class="btn sec" href="#/contas">Ver contas cadastradas</a>
    </p>
  `;
}

async function telaProfissionais() {
  const profissionais = await buscarProfissionais();

  const respostaLinks = await fetch("/api/profissionais/links");
  if (!respostaLinks.ok) {
    throw new Error("Não foi possível carregar os links dos profissionais.");
  }
  const dadosLinks = await respostaLinks.json();
  const links = dadosLinks.profissionais;

  const respostaServicos = await fetch("/api/servicos");
  if (!respostaServicos.ok) {
    throw new Error("Não foi possível carregar os serviços.");
  }

  const dadosServicos = await respostaServicos.json();
  const servicos = dadosServicos.servicos;

  const cardsProfissionais = profissionais
    .filter((p) => p.ativo !== 0)
    .map((p) => {
      const acesso = links.find((l) => l.id === p.id);

      return `
        <div class="card conta">
          <h3>${p.nome}</h3>
          <p class="suave">${p.area || "Serviço não informado"}</p>

          ${acesso ? `
            <div class="campo-link">
              <label>Link de acesso individual</label>
              <input
                type="text"
                value="${acesso.link}"
                readonly
                onclick="this.select()"
              >
              <button
                class="btn sec pequeno"
                type="button"
                onclick="copiarLinkProfissional(this)"
                data-link="${acesso.link}"
              >
                Copiar link
              </button>
            </div>
          ` : ""}

          <button class="btn perigo pequeno"
            data-desativar-profissional="${p.id}">
            Excluir
          </button>
        </div>
      `;
    }).join("");

  const cardsServicos = servicos
    .filter((s) => s.ativo !== 0)
    .map((s) => `
      <div class="card conta">
        <h3>${s.nome}</h3>
        <button class="btn perigo pequeno"
          data-desativar-servico="${s.id}">
          Excluir
        </button>
      </div>
    `).join("");

  return `
    <div class="topo">
      <div>
        <h1>Cadastros</h1>
        <p class="suave">Gerencie profissionais e serviços.</p>
      </div>
    </div>

    <form class="card painel" id="form-profissional">
      <label for="nome-profissional">Nome do profissional</label>
      <input id="nome-profissional" placeholder="Ex.: Ana Souza">

      <label for="area-profissional">Serviço</label>
      <input id="area-profissional" placeholder="Ex.: Design, Mídia paga">

      <button class="btn" type="submit">Salvar cadastro</button>
      <p class="suave">Preencha um campo ou os dois.</p>
    </form>

    <h2>Profissionais cadastrados</h2>
    <div class="grade">
      ${cardsProfissionais || '<p class="vazio">Nenhum profissional cadastrado.</p>'}
    </div>

    <h2>Serviços cadastrados</h2>
    <div class="grade">
      ${cardsServicos || '<p class="vazio">Nenhum serviço cadastrado.</p>'}
    </div>
  `;
}

async function copiarLinkProfissional(botao) {
  const link = botao.dataset.link;

  try {
    await navigator.clipboard.writeText(link);
    avisar("Link copiado com sucesso!");
  } catch (erro) {
    avisar("Não foi possível copiar o link.");
  }
}

 // ===== Tela 2: Contas =====
function telaContas(listaContas = contas) {
  const contasAtivas = listaContas.filter(
  (c) => c.ativo !== 0
);

const cards = contasAtivas.map((c) => `
  <div class="card conta">
    <h3>${c.nome}</h3>
    <div class="acoes">
      <a class="btn sec pequeno" href="#/conta/${c.id}">
        Abrir conta
      </a>
      <button class="btn perigo pequeno"
        data-desativar-conta="${c.id}">
        Excluir
      </button>
    </div>
  </div>
`).join("");

  return `<div class="topo">
    <div>
      <h1>Contas</h1>
      <p class="suave">${contasAtivas.length} clientes cadastrados</p>
    </div>
  </div>

  <form class="card painel" id="form-conta">
    <label for="nome-conta">Nome do cliente</label>
    <input id="nome-conta" name="nome" required
      placeholder="Ex.: Clínica São Lucas">
    <button class="btn" type="submit">Cadastrar cliente</button>
  </form>

  <h2>Clientes cadastrados</h2>
  <div class="grade">
    ${cards || '<p class="vazio">Nenhum cliente cadastrado ainda.</p>'}
  </div>`;
}

// ===== Tela 3: Detalhes da conta =====
let filtroProf = 0;
let filtroProfPainel = 0;

function telaConta(id) {
  const conta = porId(contas, id);

  if (!conta) {
    return '<p class="vazio">Conta não encontrada.</p>';
  }

  const daConta = tarefas.filter((t) => t.contaId === conta.id);

  const profs = profissionais.filter(
    (p) => daConta.some((t) => t.profId === p.id)
  );

  const visiveis = daConta.filter(
    (t) => !filtroProf || t.profId === filtroProf
  );

  const chips = [
    `<button class="chip ${!filtroProf ? "ativo" : ""}" data-prof="0">Todos</button>`
  ].concat(
    profs.map(
      (p) => `<button class="chip ${filtroProf === p.id ? "ativo" : ""}" data-prof="${p.id}">${p.nome}</button>`
    )
  ).join("");

  const secoes = areasEm(visiveis).map((area) => {
    const lista = visiveis.filter((t) => areaDe(t) === area);

    if (!lista.length) return "";

    return `<h2>${area}</h2>
      <div class="lista">
        ${lista.map((t) => linhaTarefa(t, false)).join("")}
      </div>`;
  }).join("");

  return `<a class="migalha" href="#/contas">← Contas</a>
    <div class="topo">
      <div>
        <h1>${conta.nome}</h1>
        <p class="suave">${daConta.length} entregas nesta conta</p>
      </div>
      <a class="btn" href="#/nova-tarefa?conta=${conta.id}">Cadastrar tarefa</a>
    </div>
    <div class="filtros" id="filtros">${chips}</div>
    ${secoes || '<p class="vazio">Nenhuma entrega para este filtro.</p>'}`;
}

// ===== Tela 4: Detalhes da tarefa =====
async function buscarAnexos(tarefaId) {
  const resposta = await fetch(`/api/tarefas/${tarefaId}/anexos`);
  if (!resposta.ok) throw new Error("Não foi possível carregar os arquivos.");
  const dados = await resposta.json();
  return dados.anexos;
}

const STATUS_ARQUIVO = {
  pendente: ["aguardando", "Aguardando aprovação"],
  ajuste: ["atrasado", "Ajuste solicitado"],
  aprovado: ["concluido", "Aprovado"],
  referencia: ["referencia", "Referência"]
};

const seloArquivo = (status) => {
  const [classe, texto] = STATUS_ARQUIVO[status] || STATUS_ARQUIVO.pendente;
  return `<span class="selo ${classe}">${texto}</span>`;
};

const dataCurta = (iso) =>
  new Date(iso).toLocaleString("pt-BR", {
    day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit"
  });

const ACAO_COMENTARIO = {
  aprovado: "✅ Aprovou",
  ajuste: "✏️ Pediu ajuste",
  nova_versao: "🔄 Nova versão"
};

function htmlConversa(comentarios) {
  if (!comentarios.length) return "";

  return `<ul class="conversa">${comentarios.map((c) => `
    <li class="msg ${c.autor_tipo === "admin" ? "msg-gestao" : "msg-prof"} ${c.acao !== "comentario" ? "msg-" + c.acao : ""}">
      <div class="msg-topo">
        <b>${escapar(c.autor_nome)}</b>
        ${ACAO_COMENTARIO[c.acao] ? `<span class="msg-acao">${ACAO_COMENTARIO[c.acao]}</span>` : ""}
        <span class="suave">${dataCurta(c.criado_em)}</span>
      </div>
      ${c.texto ? `<p>${escapar(c.texto)}</p>` : ""}
    </li>`).join("")}</ul>`;
}

function cardArquivo(a) {
  const url = `/api/anexos/${a.id}`;
  const quem = a.enviado_por_tipo === "admin"
    ? `${escapar(a.enviado_por_nome)} (gestão)`
    : escapar(a.enviado_por_nome);
  const precisaAvaliar = a.status !== "referencia";

  return `
    <article class="arquivo-card status-${a.status}" id="arquivo-${a.id}">
      <div class="arquivo-topo">
        <div>
          <a href="${url}" target="_blank" rel="noopener" class="anexo-nome">${escapar(a.nome)}</a>
          <div class="suave">
            ${a.versao > 1 ? `Versão ${a.versao} · ` : ""}${tamanhoBR(a.tamanho)} · ${quem} · ${dataCurta(a.enviado_em)}
          </div>
        </div>
        ${seloArquivo(a.status)}
      </div>

      ${a.imagem
        ? `<a href="${url}" target="_blank" rel="noopener"><img class="previa" src="${url}" alt="Prévia de ${escapar(a.nome)}" loading="lazy"></a>`
        : `<a href="${url}" target="_blank" rel="noopener" class="icone-arquivo grande">${escapar(a.extensao.toUpperCase())}</a>`}

      ${a.legenda ? `<div class="legenda"><span class="suave">Legenda</span><p>${escapar(a.legenda)}</p></div>` : ""}

      ${a.versoes_anteriores.length ? `
        <details class="versoes">
          <summary>Versões anteriores (${a.versoes_anteriores.length})</summary>
          ${a.versoes_anteriores.map((v) => `
            <a href="/api/anexos/${v.id}" target="_blank" rel="noopener">Versão ${v.versao} · ${escapar(v.nome)} · ${dataCurta(v.enviado_em)}</a>
          `).join("")}
        </details>` : ""}

      ${htmlConversa(a.comentarios)}

      <textarea id="coment-${a.id}" class="campo-comentario" rows="2"
        placeholder="${precisaAvaliar ? "Comentário ou ajuste necessário" : "Comentário"}"></textarea>
      <div class="acoes acoes-arquivo">
        <button class="btn sec pequeno" type="button" data-comentar="${a.id}">Comentar</button>
        ${precisaAvaliar ? `
          <button class="btn pequeno btn-aprovar" type="button" data-aprovar="${a.id}">Aprovar</button>
          <button class="btn pequeno btn-ajuste" type="button" data-ajuste="${a.id}">Pedir ajuste</button>` : ""}
        <button class="btn perigo pequeno empurra" type="button" data-excluir-anexo="${a.id}">Excluir</button>
      </div>
    </article>`;
}

function blocoAnexos(t, anexos) {
  const pend = anexos.filter((a) => a.status === "pendente").length;

  return `
    <h3 class="titulo-secao">
      Arquivos <span class="suave">(${anexos.length}${pend ? ` · ${pend} aguardando aprovação` : ""})</span>
    </h3>
    ${anexos.length
      ? `<div class="arquivos-lista">${anexos.map(cardArquivo).join("")}</div>`
      : '<p class="suave">Nenhum arquivo enviado ainda.</p>'}
    <form id="form-anexo" class="form-anexo" data-tarefa="${t.id}">
      <label for="arquivos" style="margin:0">Enviar referência ou briefing</label>
      <input type="file" id="arquivos" name="arquivos" multiple
        accept="${configUpload.extensoes.map((e) => "." + e).join(",")}">
      <button class="btn sec" type="submit">Enviar arquivos</button>
      <p class="suave">Arquivos da gestão entram como referência (sem aprovação). Até ${configUpload.limite_mb} MB por envio. Tudo é apagado no fechamento do mês.</p>
    </form>`;
}

async function telaTarefa(id) {
  const t = porId(tarefas, id);

  if (!t) {
    return '<p class="vazio">Tarefa não encontrada.</p>';
  }

  const conta = porId(contas, t.contaId);
  const prof = porId(profissionais, t.profId);

  let anexos = [];
  try {
    anexos = await buscarAnexos(t.id);
  } catch (erro) {
    console.error(erro);
  }

  return `<a class="migalha" href="#/conta/${conta.id}">← ${conta.nome}</a>
    <div class="card painel">
      <div class="topo" style="margin-bottom:16px">
        <h1>${t.titulo}</h1>
        ${selo(t)}
      </div>
      <dl class="detalhes">
        <div><dt>Conta do cliente</dt><dd>${conta.nome}</dd></div>
        <div><dt>Profissional responsável</dt><dd>${prof.nome} <span class="suave">(${prof.area})</span></dd></div>
        <div><dt>Prazo</dt><dd>${prazoHtml(t)}</dd></div>
        <div><dt>Status atual</dt><dd>${selo(t)}</dd></div>
      </dl>
      ${estaAtrasada(t) ? '<div class="faixa" style="margin-top:20px">Tarefa atrasada: alerta por e-mail previsto para Gabrielle (envio real será feito pelo backend).</div>' : ""}
      <label for="obs">Observação</label>
      <textarea id="obs" placeholder="Impedimentos, justificativa de atraso ou atualizações importantes">${t.obs}</textarea>
      <div class="acoes">
        <a class="btn" href="#/nova-tarefa?editar=${t.id}">Editar</a>
        <button class="btn perigo" id="excluir" data-excluir="${t.id}">Excluir</button>
      </div>
      ${blocoAnexos(t, anexos)}
    </div>`;
}

// ===== Cadastro / edição de tarefa =====
async function telaForm(params) {
  const contas = (await buscarContas())
  .filter((c) => Number(c.ativo) !== 0);

const profissionais = (await buscarProfissionais())
  .filter((p) => Number(p.ativo) !== 0);

  const idEdicao = Number(params.get("editar")) || null;
  const tarefaEdicao = idEdicao
    ? tarefas.find((t) => t.id === idEdicao)
    : null;

  if (idEdicao && !tarefaEdicao) {
  throw new Error("Tarefa não encontrada para edição.");
  }

  const respostaServicos = await fetch("/api/servicos");
  if (!respostaServicos.ok) {
    throw new Error("Não foi possível carregar os serviços.");
  }
  const dadosServicos = await respostaServicos.json();
  const servicos = dadosServicos.servicos
  .filter((s) => Number(s.ativo) !== 0);

  const opc = (lista, sel, txt) =>
    lista.map((i) =>
      `<option value="${i.id}" ${i.id === sel ? "selected" : ""}>${txt(i)}</option>`
    ).join("");
  
  const contaSel = tarefaEdicao
    ? tarefaEdicao.contaId
    : Number(params.get("conta")) || "";

  const profSel = tarefaEdicao ? tarefaEdicao.profId : "";
  const servicoSel = tarefaEdicao ? tarefaEdicao.servicoId : "";

  return `
    <a class="migalha" href="javascript:history.back()">← Voltar</a>
    <h1>${tarefaEdicao ? "Editar tarefa" : "Nova tarefa"}</h1>

    <form class="card painel" id="form" data-editar="${idEdicao || ""}">
      <label for="conta">Conta do cliente</label>
      <select id="conta" required>
        <option value="">Selecione</option>
        ${opc(contas, contaSel, (c) => c.nome)}
      </select>

      <label for="nome">Nome da entrega</label>
      <input id="nome" required placeholder="Ex.: Criar campanha"
        value="${tarefaEdicao ? tarefaEdicao.titulo : ""}">
      <label for="prof">Profissional responsável</label>
      <select id="prof" required>
        <option value="">Selecione</option>
        ${opc(profissionais, profSel, (p) => p.nome)}
      </select>

      <label for="servico">Serviço</label>
      <select id="servico" required>
        <option value="">Selecione um serviço</option>
        ${opc(servicos, servicoSel, (s) => s.nome)}
      </select>

      <label for="prazo">Prazo</label>
      <input id="prazo" type="datetime-local" required
        value="${tarefaEdicao ? paraInput(tarefaEdicao.prazo) : ""}">
      <label for="obsini">
        Observação inicial <span class="suave">(opcional)</span>
      </label>
      <textarea id="obsini">${tarefaEdicao ? tarefaEdicao.obs : ""}</textarea>

      <div class="acoes">
        <button class="btn" type="submit">
          ${tarefaEdicao ? "Salvar alterações" : "Cadastrar tarefa"}
      </button>
        <a class="btn sec" href="javascript:history.back()">Cancelar</a>
      </div>
    </form>`;
}

// ===== Tela: administradores =====
async function telaAdministradores() {
  const resposta = await fetch("/api/administradores");
  if (!resposta.ok) throw new Error("Não foi possível carregar os administradores.");
  const dados = await resposta.json();

  const cards = dados.administradores.map((a) => `
    <div class="card conta">
      <h3>${escapar(a.nome)}${a.id === adminAtual.id ? ' <span class="suave">(você)</span>' : ""}</h3>
      <div class="campo-link">
        <label>Link de acesso individual</label>
        <input type="text" value="${escapar(a.link)}" readonly onclick="this.select()">
        <button class="btn sec pequeno" type="button"
          onclick="copiarLinkProfissional(this)" data-link="${escapar(a.link)}">
          Copiar link
        </button>
      </div>
      ${a.id === adminAtual.id ? "" : `
        <button class="btn perigo pequeno" data-desativar-admin="${a.id}">
          Remover acesso
        </button>`}
    </div>
  `).join("");

  return `
    <div class="topo">
      <div>
        <h1>Administradores</h1>
        <p class="suave">Quem tem acesso completo à tela de gestão.</p>
      </div>
    </div>

    <form class="card painel" id="form-admin">
      <label for="nome-admin">Nome do administrador</label>
      <input id="nome-admin" required placeholder="Ex.: Carla Mendes">
      <button class="btn" type="submit" style="margin-top:12px">Cadastrar administrador</button>
      <p class="suave" style="margin-top:8px">
        Um link individual é gerado na hora. Envie o link para a pessoa: ao abrir, ela entra direto no painel.
      </p>
    </form>

    <h2>Administradores cadastrados</h2>
    <div class="grade">
      <div class="card conta">
        <h3>${escapar(dados.principal)}${adminAtual.principal ? ' <span class="suave">(você)</span>' : ""}</h3>
        <p class="suave">Administradora principal. O acesso usa o link do arquivo .env e não pode ser removido por aqui.</p>
      </div>
      ${cards}
    </div>
  `;
}

// ===== Menu administrativo =====
const MENU_ADMIN = [
  ["#/", "dashboard", "Painel"],
  ["#/contas", "contas", "Contas"],
  ["#/profissionais", "profissionais", "Profissionais"],
  ["#/administradores", "administradores", "Administradores"],
  ["#/nova-tarefa", "nova", "Nova tarefa"],
  ["#/meses", "meses", "Mês anterior"],
  ["#/fechamento", "fechamento", "Fechar mês"]
];

// ===== Navegação (rotas por #) =====

async function renderizar() {
  try {
    await carregarDadosReais();
  } catch (erro) {
    console.error(erro);
    $app.innerHTML =
      '<p class="vazio">Não foi possível carregar os dados. Verifique se o Flask está funcionando.</p>';
    return;
  }

  const [caminho, query] = (location.hash.slice(1) || "/").split("?");
  const params = new URLSearchParams(query || "");
  const [, rota, id] = caminho.split("/");

  let html;
  let ativo = "dashboard";

  if (rota === "profissionais") {
    try {
      html = await telaProfissionais();
    } catch (erro) {
      console.error(erro);
      html = '<p class="vazio">Não foi possível carregar os profissionais.</p>';
    }
    ativo = "profissionais";

  } else if (rota === "contas") {
    try {
      const contasReais = await buscarContas();
      html = telaContas(contasReais);
    } catch (erro) {
      console.error(erro);
      html = '<p class="vazio">Não foi possível carregar as contas. Verifique se o Flask está funcionando.</p>';
    }
    ativo = "contas";
  } else if (rota === "conta" && porId(contas, id)) {
    html = telaConta(id);
    ativo = "contas";
  } else if (rota === "tarefa" && porId(tarefas, id)) {
    html = await telaTarefa(id);
    ativo = "contas";
  } else if (rota === "administradores") {
    try {
      html = await telaAdministradores();
    } catch (erro) {
      console.error(erro);
      html = '<p class="vazio">Não foi possível carregar os administradores.</p>';
    }
    ativo = "administradores";
  } else if (rota === "nova-tarefa") {
  try {
    html = await telaForm(params);
  } catch (erro) {
    console.error(erro);
    html = '<p class="vazio">Não foi possível carregar o formulário. Verifique se o Flask está funcionando.</p>';
  }
  ativo = "nova";
  } else if (rota === "meses") {
  try {
    html = await telaMeses();
  } catch (erro) {
    html = `<p class="vazio">Não foi possível carregar os meses arquivados.</p>`;
  }
  ativo = "meses";
} else if (rota === "fechamento") {
  html = telaFechamento();
  ativo = "fechamento";
} else {
  html = telaPainel();
}

  const menu = MENU_ADMIN;

  document.getElementById("nav").innerHTML =
  `<div class="marca">Acompanhamento</div>` +
  menu.map(
    ([h, r, txt]) => `<a href="${h}" data-rota="${r}" class="${r === ativo ? "ativo" : ""}">${txt}</a>`
  ).join("");

$app.innerHTML = html;

  window.scrollTo(0, 0);

  const filtros = document.getElementById("filtros");

  if (filtros) {
    filtros.onclick = (e) => {
      if (e.target.dataset.prof === undefined) return;
      filtroProf = Number(e.target.dataset.prof);
      renderizar();
    };
  }
  
  const seletorProfPainel = document.getElementById("filtro-prof-painel");

if (seletorProfPainel) {
  seletorProfPainel.onchange = (e) => {
    filtroProfPainel = e.target.value;
    renderizar();
  };
}

const form = document.getElementById("form");

if (form) {
  form.onsubmit = async (e) => {
    e.preventDefault();

    const idEdicao = Number(form.dataset.editar) || null;

    const conta_id = Number(document.getElementById("conta").value);
    const titulo = document.getElementById("nome").value.trim();
    const profissional_id = Number(document.getElementById("prof").value);
    const servico_id = Number(document.getElementById("servico").value);
    const prazo = document.getElementById("prazo").value;
    const observacao = document.getElementById("obsini").value.trim();

    const botao = form.querySelector('button[type="submit"]');
    botao.disabled = true;

    try {
      const resposta = await fetch(
        idEdicao
          ? `/api/tarefas/${idEdicao}`
          : "/api/tarefas",
        {
          method: idEdicao ? "PATCH" : "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            conta_id,
            profissional_id,
            servico_id,
            titulo,
            prazo: prazo.replace("T", " "),
            observacao,
          }),
        }
      );

      const dados = await resposta.json();

      if (!resposta.ok) {
        throw new Error(
          dados.erro || "Não foi possível salvar a tarefa."
        );
      }

      avisar(
        idEdicao
          ? "Tarefa atualizada com sucesso!"
          : "Tarefa cadastrada com sucesso!"
      );

      location.hash = "#/";
    } catch (erro) {
      avisar(erro.message || "Não foi possível salvar a tarefa.");
      botao.disabled = false;
    }
  };
}
  
const formProfissional = document.getElementById("form-profissional");

if (formProfissional) {
  formProfissional.onsubmit = async (e) => {
    e.preventDefault();

    const nome = document
      .getElementById("nome-profissional").value.trim();

    const servico = document
      .getElementById("area-profissional").value.trim();

    if (!nome && !servico) {
      avisar("Preencha o nome, o serviço ou ambos.");
      return;
    }

    const botao = formProfissional.querySelector(
      'button[type="submit"]'
    );
    botao.disabled = true;

    try {
      const resposta = await fetch("/api/profissionais", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ nome, servico })
      });

      const dados = await resposta.json();

      if (!resposta.ok) {
        throw new Error(dados.erro || "Erro ao salvar cadastro.");
      }

      avisar(dados.mensagem || "Cadastro realizado com sucesso!");
      await renderizar();

    } catch (erro) {
      avisar(erro.message || "Não foi possível cadastrar.");
      botao.disabled = false;
    }
  };
}

  const formAnexo = document.getElementById("form-anexo");

  if (formAnexo) {
    formAnexo.onsubmit = async (e) => {
      e.preventDefault();

      const campo = document.getElementById("arquivos");
      if (!campo.files.length) {
        avisar("Selecione pelo menos um arquivo.");
        return;
      }

      const limite = configUpload.limite_mb * 1024 * 1024;
      const total = [...campo.files].reduce((s, f) => s + f.size, 0);
      if (total > limite) {
        avisar(`Os arquivos somam mais de ${configUpload.limite_mb} MB.`);
        return;
      }

      const corpo = new FormData();
      [...campo.files].forEach((f) => corpo.append("arquivos", f));

      const botao = formAnexo.querySelector('button[type="submit"]');
      botao.disabled = true;
      botao.textContent = "Enviando...";

      try {
        const resposta = await fetch(
          `/api/tarefas/${formAnexo.dataset.tarefa}/anexos`,
          { method: "POST", body: corpo }
        );
        const dados = await resposta.json();

        if (!resposta.ok) {
          throw new Error(dados.erro || "Não foi possível enviar os arquivos.");
        }

        await renderizar();
        avisar(dados.mensagem || "Arquivos enviados!");
      } catch (erro) {
        avisar(erro.message || "Erro ao enviar os arquivos.");
        botao.disabled = false;
        botao.textContent = "Enviar arquivos";
      }
    };
  }

  const formAdmin = document.getElementById("form-admin");

  if (formAdmin) {
    formAdmin.onsubmit = async (e) => {
      e.preventDefault();

      const nome = document.getElementById("nome-admin").value.trim();
      if (!nome) return;

      const botao = formAdmin.querySelector('button[type="submit"]');
      botao.disabled = true;

      try {
        const resposta = await fetch("/api/administradores", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ nome })
        });
        const dados = await resposta.json();

        if (!resposta.ok) {
          throw new Error(dados.erro || "Não foi possível cadastrar.");
        }

        await renderizar();
        avisar(dados.mensagem || "Administrador cadastrado!");
      } catch (erro) {
        avisar(erro.message || "Erro ao cadastrar administrador.");
        botao.disabled = false;
      }
    };
  }
}
$app.addEventListener("submit", async (e) => {
  console.log("FORMULÁRIO DE CONTA ACIONADO");
  if (e.target.id !== "form-conta") return;

  e.preventDefault();

  const campoNome = e.target.querySelector('[name="nome"]');
  const nome = campoNome.value.trim();

  if (!nome) return;

  try {
    const resposta = await fetch("/api/contas", {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({ nome })
    });

    const resultado = await resposta.json();

    if (!resposta.ok) {
      throw new Error(resultado.erro || "Erro ao cadastrar cliente.");
    }

    avisar("Cliente cadastrado com sucesso!");
    await renderizar();

  } catch (erro) {
    avisar(erro.message);
  }
});
// ==
 // ===== Ações conectadas ao backend =====
$app.addEventListener("click", async (e) => {
  const tg = e.target.closest("[data-toggle]");

  if (tg) {
    const t = porId(tarefas, tg.dataset.toggle);
    if (!t) return;

    const novoStatus =
      t.status === "concluido" ? "andamento" : "concluido";

    tg.disabled = true;

    try {
      const resposta = await fetch(
        `/api/tarefas/${t.id}/status`,
        {
          method: "PATCH",
          headers: {
            "Content-Type": "application/json"
          },
          body: JSON.stringify({ status: novoStatus })
        }
      );

      const dados = await resposta.json();

      if (!resposta.ok) {
        throw new Error(
          dados.erro || "Não foi possível atualizar o status."
        );
      }

      await renderizar();
      avisar("Status atualizado e salvo no banco!");

    } catch (erro) {
      avisar(erro.message || "Erro ao atualizar o status.");
      tg.disabled = false;
    }

    return;
  }

  
const so = e.target.closest("[data-salvar-obs]");

if (so) {
  const id = Number(so.dataset.salvarObs);
  const campo = document.getElementById("obs" + id);

  if (!campo) return;

  so.disabled = true;

  try {
    const resposta = await fetch(
      `/api/tarefas/${id}/observacao`,
      {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json"
        },
        body: JSON.stringify({
          observacao: campo.value
        })
      }
    );

    const dados = await resposta.json();

    if (!resposta.ok) {
      throw new Error(
        dados.erro || "Não foi possível salvar a observação."
      );
    }

    const tarefa = porId(tarefas, id);
    if (tarefa) tarefa.obs = campo.value;

    avisar("Observação salva no banco de dados!");

  } catch (erro) {
    avisar(erro.message || "Erro ao salvar a observação.");
  } finally {
    so.disabled = false;
  }

  return;
}

  const fs = e.target.closest("[data-status]");

  if (fs) {
    const y = window.scrollY;
    filtroStatus = fs.dataset.status;
    await renderizar();
    window.scrollTo(0, y);
    return;
  }

  // Baixar relatório em PDF
if (e.target.closest("#baixar-pdf")) {
  window.location.href = "/api/relatorio-mensal";
  return;
}

// Fechar mês
if (e.target.closest("#arquivar")) {
  const confirmou = window.confirm(
    "Tem certeza de que deseja fechar o mês?\n\n" +
    "Todas as tarefas cadastradas serão excluídas, inclusive as futuras, " +
    "junto com os arquivos anexados. " +
    "Os registros de alertas também serão apagados.\n\n" +
    "O histórico guardará apenas o resumo mensal. Essa ação não poderá ser desfeita."
  );

  if (!confirmou) return;

  try {
    const resposta = await fetch("/api/fechamento", {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({ confirmar: true })
    });

    const resultado = await resposta.json();

    if (!resposta.ok) {
      throw new Error(resultado.erro || "Não foi possível fechar o mês.");
    }

    avisar("Mês fechado com sucesso!");
    location.hash = "#/meses";

  } catch (erro) {
    avisar(erro.message);
  }

  return;
}

const botaoArquivo = e.target.closest("[data-comentar], [data-aprovar], [data-ajuste]");

if (botaoArquivo) {
  const ds = botaoArquivo.dataset;
  const id = ds.comentar || ds.aprovar || ds.ajuste;
  const campo = document.getElementById("coment-" + id);
  const texto = campo ? campo.value.trim() : "";

  let url;
  let corpo;
  if (ds.comentar) {
    if (!texto) { avisar("Escreva um comentário."); return; }
    url = `/api/anexos/${id}/comentarios`;
    corpo = { texto };
  } else if (ds.ajuste) {
    if (!texto) { avisar("Descreva o ajuste no campo de comentário."); campo && campo.focus(); return; }
    url = `/api/anexos/${id}/avaliar`;
    corpo = { acao: "ajuste", comentario: texto };
  } else {
    url = `/api/anexos/${id}/avaliar`;
    corpo = { acao: "aprovar", comentario: texto };
  }

  botaoArquivo.disabled = true;

  try {
    const resposta = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(corpo)
    });
    const dados = await resposta.json();

    if (!resposta.ok) throw new Error(dados.erro || "Não foi possível salvar.");

    const y = window.scrollY;
    await renderizar();
    window.scrollTo(0, y);
    avisar(dados.mensagem || "Salvo!");
  } catch (erro) {
    avisar(erro.message || "Erro ao salvar.");
    botaoArquivo.disabled = false;
  }

  return;
}

const botaoExcluirAnexo = e.target.closest("[data-excluir-anexo]");

if (botaoExcluirAnexo) {
  if (!window.confirm("Excluir este arquivo, todas as versões e os comentários? Essa ação não poderá ser desfeita.")) return;

  botaoExcluirAnexo.disabled = true;

  try {
    const resposta = await fetch(
      `/api/anexos/${botaoExcluirAnexo.dataset.excluirAnexo}`,
      { method: "DELETE" }
    );
    const dados = await resposta.json();

    if (!resposta.ok) {
      throw new Error(dados.erro || "Não foi possível excluir o arquivo.");
    }

    await renderizar();
    avisar("Arquivo excluído.");
  } catch (erro) {
    avisar(erro.message || "Erro ao excluir o arquivo.");
    botaoExcluirAnexo.disabled = false;
  }

  return;
}

const botoesDesativar = [
  {
    seletor: "[data-desativar-conta]",
    atributo: "desativarConta",
    tipo: "conta",
    rota: "contas",
    nome: "conta"
  },
  {
    seletor: "[data-desativar-profissional]",
    atributo: "desativarProfissional",
    tipo: "profissional",
    rota: "profissionais",
    nome: "profissional"
  },
  {
    seletor: "[data-desativar-admin]",
    atributo: "desativarAdmin",
    tipo: "administrador",
    rota: "administradores",
    nome: "administrador"
  },
  {
    seletor: "[data-desativar-servico]",
    atributo: "desativarServico",
    tipo: "serviço",
    rota: "servicos",
    nome: "serviço"
  }
];

for (const item of botoesDesativar) {
  const botao = e.target.closest(item.seletor);

  if (!botao) continue;

  const id = Number(botao.dataset[item.atributo]);

  if (!window.confirm(
    `Deseja realmente desativar este cadastro de ${item.nome}?`
  )) return;

  botao.disabled = true;

  try {
    const resposta = await fetch(
      `/api/${item.rota}/${id}/desativar`,
      { method: "PATCH" }
    );

    const dados = await resposta.json();

    if (!resposta.ok) {
      throw new Error(dados.erro || "Não foi possível desativar.");
    }

    await renderizar();
    avisar("Cadastro desativado com sucesso!");
  } catch (erro) {
    avisar(erro.message || "Erro ao desativar cadastro.");
    botao.disabled = false;
  }

  return;
}

const botaoExcluir = e.target.closest("[data-excluir]");

if (botaoExcluir) {
  const id = Number(botaoExcluir.dataset.excluir);

  const confirmar = window.confirm(
    "Tem certeza de que deseja excluir esta tarefa? Os arquivos anexados também serão apagados. Essa ação não poderá ser desfeita."
  );

  if (!confirmar) return;

  botaoExcluir.disabled = true;

  try {
    const resposta = await fetch(`/api/tarefas/${id}`, {
      method: "DELETE"
    });

    const dados = await resposta.json();

    if (!resposta.ok) {
      throw new Error(dados.erro || "Não foi possível excluir a tarefa.");
    }

    window.location.hash = "#/minhas-tarefas";
    await renderizar();
    avisar("Tarefa excluída com sucesso!");

  } catch (erro) {
    avisar(erro.message || "Erro ao excluir a tarefa.");
    botaoExcluir.disabled = false;
  }

  return;
}

});

$app.addEventListener("input", (e) => {
  if (e.target.id === "confirma") {
    document.getElementById("apagar").disabled =
      e.target.value.trim() !== "APAGAR";
  }
});

$app.addEventListener("change", (e) => {
  if (e.target.id === "perfil") {
    perfil = Number(e.target.value);
    location.hash = "#/";
    renderizar();
  }
});

// ===== Atualização automática (aba aberta o dia todo) =====
// A cada minuto, se a aba estiver visível e ninguém estiver digitando.
function alguemDigitando() {
  const ativo = document.activeElement;
  if (ativo && ["INPUT", "TEXTAREA", "SELECT"].includes(ativo.tagName)) return true;

  return [...$app.querySelectorAll("textarea, input:not([type=file]):not([readonly])")]
    .some((el) => el.value.trim() !== "" && el.defaultValue !== el.value)
    || [...$app.querySelectorAll("input[type=file]")].some((el) => el.files.length);
}

setInterval(async () => {
  const rota = (location.hash.slice(1) || "/").split("?")[0].split("/")[1] || "";
  const rotasVivas = ["", "conta", "tarefa", "contas"];

  if (document.visibilityState !== "visible") return;
  if (!rotasVivas.includes(rota)) return;
  if (alguemDigitando()) return;

  const y = window.scrollY;
  await renderizar();
  window.scrollTo(0, y);
}, 60000);

window.addEventListener("hashchange", () => {
  if (!location.hash.startsWith("#/conta/")) {
    filtroProf = 0;
  }
  renderizar();
});

renderizar();
