import { ativosMock, carteiraMock, investidorMock } from "./mockData.js";

export const modoSimulado = import.meta.env.VITE_USE_MOCK === "true";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "/api").replace(/\/$/, "");

async function requisicao(path, { token, ...options } = {}) {
  let response;

  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      headers: {
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        ...(options.headers ?? {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      signal: AbortSignal.timeout(10000),
    });
  } catch {
    const err = new Error(
      path === "/ordens" && options.method === "POST"
        ? "Falha de comunicação ao enviar ordem. Você pode reenviar com segurança (idempotência ativa)."
        : "Não foi possível acessar o servidor. Confira a conexão e tente novamente.",
    );
    err.isNetworkError = true;
    throw err;
  }

  if (response.status === 204) {
    return null;
  }

  const data = await response.json().catch(() => null);

  if (!response.ok) {
    const detalhe = data?.detail || data?.message;
    const mensagem = Array.isArray(detalhe)
      ? detalhe.map((item) => item.msg).join("; ")
      : detalhe;

    const erro = new Error(
      typeof mensagem === "string"
        ? mensagem
        : `Requisição rejeitada (${response.status}).`,
    );
    erro.status = response.status;
    throw erro;
  }

  if (data === null) {
    throw new Error("O servidor retornou uma resposta sem dados válidos.");
  }

  return data;
}

export async function register(nome, email, senha) {
  if (modoSimulado) {
    return {
      access_token: "mock-token",
      investidor: { ...investidorMock, nome, email },
    };
  }
  const resposta = await requisicao("/auth/register", {
    method: "POST",
    body: JSON.stringify({ nome, email, senha }),
  });
  return {
    access_token: resposta.token_sessao,
    expira_em: resposta.expira_em,
    investidor: resposta.investidor,
  };
}

export async function login(email, senha) {
  if (modoSimulado) {
    return {
      access_token: "mock-token",
      investidor: investidorMock,
    };
  }
  const resposta = await requisicao("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, senha }),
  });
  return {
    access_token: resposta.token_sessao,
    expira_em: resposta.expira_em,
    investidor: resposta.investidor,
  };
}

export async function logout(token) {
  if (modoSimulado) return;
  await requisicao("/auth/logout", {
    method: "POST",
    token,
  });
}

export async function getMe(token) {
  if (modoSimulado) return investidorMock;
  return requisicao("/auth/me", { token });
}

export async function getAtivos() {
  if (modoSimulado) return structuredClone(ativosMock);
  return requisicao("/ativos");
}

export async function getCarteira(token) {
  if (modoSimulado) return structuredClone(carteiraMock);
  return requisicao("/carteira", { token });
}

export async function getLivroOfertas(ativoCodigo = "") {
  if (modoSimulado) return [];
  const query = ativoCodigo ? `?ativo_codigo=${encodeURIComponent(ativoCodigo)}` : "";
  return requisicao(`/livro-ofertas${query}`);
}

export async function enviarOrdem(
  token,
  { ativo_codigo, tipo_operacao, quantidade, preco_limite, client_order_id },
) {
  return requisicao("/ordens", {
    method: "POST",
    token,
    body: JSON.stringify({
      ativo_codigo,
      tipo_operacao: tipo_operacao.toUpperCase(),
      quantidade,
      preco_limite,
      client_order_id: client_order_id || undefined,
    }),
  });
}

export async function cancelarOrdem(token, ordemId) {
  return requisicao(`/ordens/${ordemId}`, {
    method: "DELETE",
    token,
  });
}

export async function getMinhasOrdens(token) {
  if (modoSimulado) return [];
  return requisicao("/ordens/minhas", { token });
}

export async function getOrdensAbertas() {
  if (modoSimulado) return [];
  return requisicao("/ordens/abertas");
}

export async function getRastreamentoOrdem(token, ordemId) {
  return requisicao(`/ordens/${ordemId}/rastreamento`, { token });
}

export async function getNegociacoes() {
  if (modoSimulado) return [];
  return requisicao("/negociacoes?limit=40");
}

export async function getMinhasNegociacoes(token) {
  if (modoSimulado) return [];
  return requisicao("/negociacoes/minhas?limit=40", { token });
}

export async function getRanking() {
  if (modoSimulado) return [];
  return requisicao("/ranking");
}

export async function getEventosEconomicos() {
  if (modoSimulado) return [];
  return requisicao("/eventos-economicos?limit=15");
}

export async function publicarEventoEconomico(token, payload) {
  return requisicao("/eventos-economicos", {
    method: "POST",
    token,
    body: JSON.stringify(payload),
  });
}

export async function getMetricas() {
  if (modoSimulado) return null;
  return requisicao("/metrics");
}

export async function getOnline() {
  if (modoSimulado) return { conexoes_ativas: 1, investidores_online: 1, usuarios: [] };
  return requisicao("/mercado/online");
}
