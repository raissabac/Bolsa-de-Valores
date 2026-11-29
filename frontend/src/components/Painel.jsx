import { useCallback, useEffect, useRef, useState } from "react";
import {
  cancelarOrdem,
  getAtivos,
  getCarteira,
  getEventosEconomicos,
  getLivroOfertas,
  getMetricas,
  getMinhasNegociacoes,
  getMinhasOrdens,
  getNegociacoes,
  getOnline,
  getRanking,
  getRastreamentoOrdem,
  modoSimulado,
} from "../services/api.js";
import { criarConexaoWebSocket } from "../services/websocket.js";
import AtividadeMercado from "./AtividadeMercado.jsx";
import FormularioOrdem from "./FormularioOrdem.jsx";
import HistoricoNegociacoes from "./HistoricoNegociacoes.jsx";
import LivroOfertas from "./LivroOfertas.jsx";
import RankingObservabilidade from "./RankingObservabilidade.jsx";

function moeda(valor) {
  if (valor == null) return "—";
  return new Intl.NumberFormat("pt-BR", {
    style: "currency",
    currency: "BRL",
  }).format(valor);
}

const EVENTOS_FEED = new Set([
  "NOVA_ORDEM",
  "TRADE_EXECUTED",
  "ORDEM_CANCELADA",
  "ECONOMIC_EVENT",
  "MARKET_UPDATED",
]);

export default function Painel({
  sessao,
  onSair,
  saindo,
  erroSaida,
  onSessaoExpirada,
}) {
  const [ativos, setAtivos] = useState([]);
  const [carteira, setCarteira] = useState(null);
  const [livros, setLivros] = useState([]);
  const [ativoBook, setAtivoBook] = useState("ORAT");
  const [minhasOrdens, setMinhasOrdens] = useState([]);
  const [negociacoesMercado, setNegociacoesMercado] = useState([]);
  const [minhasNegociacoes, setMinhasNegociacoes] = useState([]);
  const [ranking, setRanking] = useState([]);
  const [eventosEconomicos, setEventosEconomicos] = useState([]);
  const [metricas, setMetricas] = useState(null);
  const [onlineInfo, setOnlineInfo] = useState({ conexoes_ativas: 0, investidores_online: 0, usuarios: [] });
  const [eventosWs, setEventosWs] = useState([]);

  const [carregando, setCarregando] = useState(true);
  const [erro, setErro] = useState("");
  const [wsEstado, setWsEstado] = useState("Conectando...");
  const [ultimoSync, setUltimoSync] = useState("");
  const [cancelandoId, setCancelandoId] = useState(null);
  const [rastreamento, setRastreamento] = useState(null);

  const ultimaSeqWsRef = useRef(0);
  const debounceSyncRef = useRef(null);

  const reconciliarEstado = useCallback(
    async (silencioso = false) => {
      if (!silencioso) {
        setCarregando(true);
      }
      setErro("");

      try {
        const [
          listaAtivos,
          dadosCarteira,
          dadosLivros,
          ordensUser,
          tradesMercado,
          tradesUser,
          dadosRanking,
          dadosEventos,
          dadosMetricas,
          dadosOnline,
        ] = await Promise.all([
          getAtivos(),
          getCarteira(sessao.access_token),
          getLivroOfertas(),
          getMinhasOrdens(sessao.access_token),
          getNegociacoes(),
          getMinhasNegociacoes(sessao.access_token),
          getRanking(),
          getEventosEconomicos(),
          getMetricas(),
          getOnline(),
        ]);

        setAtivos(listaAtivos);
        setCarteira(dadosCarteira);
        setLivros(dadosLivros);
        setMinhasOrdens(ordensUser);
        setNegociacoesMercado(tradesMercado);
        setMinhasNegociacoes(tradesUser);
        setRanking(dadosRanking);
        setEventosEconomicos(dadosEventos);
        setMetricas(dadosMetricas);
        setOnlineInfo(dadosOnline);
        setUltimoSync(new Date().toLocaleTimeString("pt-BR"));
      } catch (error) {
        if (error.status === 401) {
          onSessaoExpirada();
          return;
        }
        setErro(error.message);
      } finally {
        if (!silencioso) {
          setCarregando(false);
        }
      }
    },
    [sessao.access_token, onSessaoExpirada],
  );

  const agendarReconciliacao = useCallback(() => {
    clearTimeout(debounceSyncRef.current);
    debounceSyncRef.current = setTimeout(() => {
      reconciliarEstado(true);
    }, 250);
  }, [reconciliarEstado]);

  // Carga inicial completa
  useEffect(() => {
    reconciliarEstado(false);
    return () => clearTimeout(debounceSyncRef.current);
  }, [reconciliarEstado]);

  // WebSocket com backoff exponencial, detecção de eventos fora de ordem e reconciliação automática
  useEffect(() => {
    if (modoSimulado) {
      setWsEstado("Modo simulado");
      return;
    }

    let encerrado = false;
    let conexao = null;
    let timerReconexao = null;
    let tentativa = 0;
    let jaConectouAntes = false;

    function conectar() {
      if (encerrado) return;
      setWsEstado(jaConectouAntes ? "Reconectando..." : "Conectando...");
      conexao = criarConexaoWebSocket(sessao.access_token);

      conexao.onopen = () => {
        if (encerrado) return;
        const foiReconexao = jaConectouAntes;
        jaConectouAntes = true;
        tentativa = 0;
        setWsEstado(foiReconexao ? "Reconectado (estado reconciliado)" : "Conectado em tempo real");
        if (foiReconexao) {
          // Reconcilia estado completo via HTTP após reconexão (Seção 7.1 e 8.1)
          ultimaSeqWsRef.current = 0;
          reconciliarEstado(true);
        }
      };

      conexao.onmessage = (event) => {
        if (encerrado) return;
        try {
          const msg = JSON.parse(event.data);
          if (msg.evento === "PONG") return;

          // Proteção contra eventos fora de ordem (Risco 6 da documentação)
          if (typeof msg.sequencia_evento === "number") {
            if (msg.sequencia_evento <= ultimaSeqWsRef.current) {
              return;
            }
            ultimaSeqWsRef.current = msg.sequencia_evento;
          }

          if (msg.evento === "ONLINE_USERS_UPDATED" && msg.dados) {
            setOnlineInfo(msg.dados);
            return;
          }

          if (EVENTOS_FEED.has(msg.evento)) {
            setEventosWs((anteriores) => [msg, ...anteriores].slice(0, 25));
          }

          if (
            [
              "NOVA_ORDEM",
              "TRADE_EXECUTED",
              "ORDER_BOOK_UPDATED",
              "ORDEM_CANCELADA",
              "PORTFOLIO_UPDATED",
              "ECONOMIC_EVENT",
            ].includes(msg.evento)
          ) {
            agendarReconciliacao();
          }
        } catch {
          // Ignora frames malformados sem derrubar o cliente
        }
      };

      conexao.onerror = () => {
        if (!encerrado) {
          setWsEstado("Falha na comunicação em tempo real");
        }
      };

      conexao.onclose = () => {
        if (encerrado) return;
        const atrasoMs = Math.min(15000, 1000 * 2 ** tentativa);
        tentativa += 1;
        setWsEstado(`Desconectado — tentando reconectar em ${Math.round(atrasoMs / 1000)}s...`);
        timerReconexao = setTimeout(conectar, atrasoMs);
      };
    }

    conectar();

    return () => {
      encerrado = true;
      clearTimeout(timerReconexao);
      conexao?.close();
    };
  }, [sessao.access_token, agendarReconciliacao, reconciliarEstado]);

  async function handleCancelar(ordemId) {
    setCancelandoId(ordemId);
    setErro("");
    try {
      await cancelarOrdem(sessao.access_token, ordemId);
      await reconciliarEstado(true);
    } catch (error) {
      setErro(error.message);
    } finally {
      setCancelandoId(null);
    }
  }

  async function handleRastrear(ordemId) {
    try {
      const dados = await getRastreamentoOrdem(sessao.access_token, ordemId);
      setRastreamento(dados);
    } catch (error) {
      setErro(error.message);
    }
  }

  const wsOk = wsEstado.startsWith("Conectado") || wsEstado.startsWith("Reconectado");

  return (
    <main className="painel">
      <header className="cabecalho">
        <div>
          <h1>Bolsa de Valores — Home Broker</h1>
          <p>
            Investidor: <strong>{sessao.investidor.nome}</strong> ({sessao.investidor.email})
          </p>
        </div>

        <div className="cabecalho-acoes">
          <span className={wsOk ? "status-pill ok" : "status-pill alerta"} role="status">
            {wsEstado}
          </span>
          <span className="status-pill neutro">
            Online: {onlineInfo.investidores_online} ({onlineInfo.conexoes_ativas} WS)
          </span>
          <button
            type="button"
            className="btn-secundario"
            disabled={carregando}
            onClick={() => reconciliarEstado(false)}
          >
            Reconciliar {ultimoSync ? `(${ultimoSync})` : ""}
          </button>
          <button type="button" onClick={onSair} disabled={saindo}>
            {saindo ? "Saindo..." : "Sair"}
          </button>
        </div>
      </header>

      {erroSaida && (
        <p className="erro" role="alert">
          {erroSaida}
        </p>
      )}

      {erro && (
        <p className="erro" role="alert">
          {erro}
        </p>
      )}

      {carregando && !carteira && <p role="status">Carregando estado do mercado...</p>}

      {carteira && (
        <>
          <div className="resumo-4">
            <section className="card">
              <h2>Saldo disponível</h2>
              <p className="valor">{moeda(carteira.saldo_disponivel)}</p>
            </section>

            <section className="card">
              <h2>Saldo reservado em ordens</h2>
              <p className="valor">{moeda(carteira.saldo_reservado)}</p>
            </section>

            <section className="card">
              <h2>Patrimônio total</h2>
              <p className="valor">{moeda(carteira.patrimonio_total)}</p>
            </section>

            <section className="card">
              <h2>Lucro / Prejuízo da carteira</h2>
              <p
                className={`valor ${carteira.lucro_prejuizo_total >= 0 ? "positivo" : "negativo"}`}
              >
                {carteira.lucro_prejuizo_total >= 0 ? "+" : ""}
                {moeda(carteira.lucro_prejuizo_total)}
              </p>
              <small className={carteira.rentabilidade_percentual >= 0 ? "positivo" : "negativo"}>
                {carteira.rentabilidade_percentual >= 0 ? "+" : ""}
                {carteira.rentabilidade_percentual.toFixed(2)}% sobre posições
              </small>
            </section>
          </div>

          <section className="card">
            <h2>Ativos negociáveis</h2>
            <div className="tabela">
              <table>
                <thead>
                  <tr>
                    <th>Código</th>
                    <th>Empresa</th>
                    <th>Inicial</th>
                    <th>Preço Atual</th>
                    <th>Variação</th>
                    <th>Melhor Compra</th>
                    <th>Melhor Venda</th>
                    <th>Volume</th>
                  </tr>
                </thead>
                <tbody>
                  {ativos.map((ativo) => (
                    <tr
                      key={ativo.codigo}
                      className="linha-clicavel"
                      onClick={() => setAtivoBook(ativo.codigo)}
                    >
                      <td><strong>{ativo.codigo}</strong></td>
                      <td>{ativo.nome_empresa}</td>
                      <td>{moeda(ativo.preco_inicial)}</td>
                      <td><strong>{moeda(ativo.preco_atual)}</strong></td>
                      <td className={ativo.variacao_percentual >= 0 ? "positivo" : "negativo"}>
                        {ativo.variacao_percentual >= 0 ? "+" : ""}
                        {ativo.variacao_percentual.toFixed(2)}%
                      </td>
                      <td className="positivo">{moeda(ativo.melhor_compra)}</td>
                      <td className="negativo">{moeda(ativo.melhor_venda)}</td>
                      <td>{ativo.volume_negociado}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <LivroOfertas
            livros={livros}
            ativoSelecionado={ativoBook}
            onSelecionarAtivo={setAtivoBook}
          />

          <div className="grid-duplo">
            <FormularioOrdem
              ativos={ativos}
              token={sessao.access_token}
              atualizando={carregando}
              onProcessada={() => reconciliarEstado(true)}
            />

            <section className="card">
              <h2>Minha carteira</h2>
              {carteira.posicoes.length === 0 ? (
                <p className="vazio">Você ainda não possui ações em carteira.</p>
              ) : (
                <div className="tabela">
                  <table>
                    <thead>
                      <tr>
                        <th>Ativo</th>
                        <th>Total</th>
                        <th>Disp. / Res.</th>
                        <th>Preço Médio</th>
                        <th>Atual</th>
                        <th>Lucro/Prejuízo</th>
                      </tr>
                    </thead>
                    <tbody>
                      {carteira.posicoes.map((pos) => (
                        <tr key={pos.ativo_codigo}>
                          <td><strong>{pos.ativo_codigo}</strong></td>
                          <td>{pos.quantidade}</td>
                          <td>
                            {pos.quantidade_disponivel} / {pos.quantidade_reservada}
                          </td>
                          <td>{moeda(pos.preco_medio)}</td>
                          <td>{moeda(pos.preco_atual)}</td>
                          <td className={pos.lucro_prejuizo >= 0 ? "positivo" : "negativo"}>
                            {pos.lucro_prejuizo >= 0 ? "+" : ""}
                            {moeda(pos.lucro_prejuizo)} ({pos.variacao_percentual.toFixed(1)}%)
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </div>

          <section className="card">
            <h2>Minhas ordens</h2>
            {minhasOrdens.length === 0 ? (
              <p className="vazio">Você ainda não enviou ordens.</p>
            ) : (
              <div className="tabela">
                <table>
                  <thead>
                    <tr>
                      <th>ID / Seq</th>
                      <th>Ativo</th>
                      <th>Operação</th>
                      <th>Exec / Total</th>
                      <th>Preço Limite</th>
                      <th>Status</th>
                      <th>Ações</th>
                    </tr>
                  </thead>
                  <tbody>
                    {minhasOrdens.slice(0, 20).map((ordem) => {
                      const podeCancelar =
                        ordem.status === "ABERTA" ||
                        ordem.status === "PARCIALMENTE_EXECUTADA";
                      return (
                        <tr key={ordem.ordem_id}>
                          <td>
                            #{ordem.ordem_id} <small>(seq {ordem.sequencia})</small>
                          </td>
                          <td><strong>{ordem.ativo_codigo}</strong></td>
                          <td className={ordem.tipo_operacao === "COMPRA" ? "positivo" : "negativo"}>
                            {ordem.tipo_operacao}
                          </td>
                          <td>
                            {ordem.quantidade_executada} / {ordem.quantidade}
                          </td>
                          <td>{moeda(ordem.preco_limite)}</td>
                          <td>
                            <span className={`badge status-${ordem.status.toLowerCase()}`}>
                              {ordem.status}
                            </span>
                          </td>
                          <td className="celula-acoes">
                            {podeCancelar && (
                              <button
                                type="button"
                                className="btn-perigo-sm"
                                disabled={cancelandoId === ordem.ordem_id}
                                onClick={() => handleCancelar(ordem.ordem_id)}
                              >
                                {cancelandoId === ordem.ordem_id ? "..." : "Cancelar"}
                              </button>
                            )}
                            <button
                              type="button"
                              className="btn-secundario-sm"
                              onClick={() => handleRastrear(ordem.ordem_id)}
                            >
                              Auditoria
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}

            {rastreamento && (
              <div className="painel-auditoria">
                <div className="topo-secao">
                  <h3>
                    Trilha de observabilidade — Ordem #{rastreamento.ordem_id} (
                    {rastreamento.status_atual})
                  </h3>
                  <button
                    type="button"
                    className="btn-secundario-sm"
                    onClick={() => setRastreamento(null)}
                  >
                    Fechar
                  </button>
                </div>
                <ol className="trilha-lista">
                  {rastreamento.eventos.map((ev) => (
                    <li key={ev.id}>
                      <strong>{ev.tipo_evento}</strong> —{" "}
                      <code>{ev.detalhes || "{}"}</code>{" "}
                      <small>(corr: {ev.correlation_id.slice(0, 8)})</small>
                    </li>
                  ))}
                </ol>
              </div>
            )}
          </section>

          <HistoricoNegociacoes
            negociacoesMercado={negociacoesMercado}
            minhasNegociacoes={minhasNegociacoes}
          />

          <RankingObservabilidade
            ranking={ranking}
            eventosEconomicos={eventosEconomicos}
            metricas={metricas}
            token={sessao.access_token}
            investidorId={sessao.investidor.id}
            onEventoCriado={() => reconciliarEstado(true)}
          />

          <AtividadeMercado eventosWs={eventosWs} />
        </>
      )}
    </main>
  );
}
