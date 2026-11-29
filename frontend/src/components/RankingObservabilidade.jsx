import { useState } from "react";
import { publicarEventoEconomico } from "../services/api.js";

function moeda(valor) {
  return new Intl.NumberFormat("pt-BR", {
    style: "currency",
    currency: "BRL",
  }).format(valor);
}

const EVENTOS_RAPIDOS = [
  {
    ativo_codigo: "ORAT",
    titulo: "Orama Tecnologia supera meta de receita anual",
    descricao: "Forte demanda corporativa impulsiona projeções de lucro da ORAT.",
    impacto: "POSITIVO",
    intensidade: 0.06,
  },
  {
    ativo_codigo: "BAC",
    titulo: "Bacar Business sofre revisão negativa de mercado",
    descricao: "Relatório setorial aponta desaceleração temporária nos contratos da BAC.",
    impacto: "NEGATIVO",
    intensidade: 0.05,
  },
  {
    ativo_codigo: "LISB",
    titulo: "Lisboa Systems firma parceria global em nuvem",
    descricao: "Novo acordo amplia receitas recorrentes da LISB em mercados internacionais.",
    impacto: "POSITIVO",
    intensidade: 0.05,
  },
  {
    ativo_codigo: null,
    titulo: "Choque macroeconômico eleva volatilidade geral",
    descricao: "Decisão inesperada de política monetária pressiona os ativos listados.",
    impacto: "NEGATIVO",
    intensidade: 0.05,
  },
];

export default function RankingObservabilidade({
  ranking,
  eventosEconomicos,
  metricas,
  token,
  investidorId,
  onEventoCriado,
}) {
  const [publicando, setPublicando] = useState(false);
  const [msgEvento, setMsgEvento] = useState("");

  async function dispararEvento(preset) {
    setPublicando(true);
    setMsgEvento("");
    try {
      await publicarEventoEconomico(token, {
        ...preset,
        origem: "HOME_BROKER",
      });
      setMsgEvento(`Evento publicado: "${preset.titulo}"`);
      onEventoCriado();
    } catch (error) {
      setMsgEvento(error.message);
    } finally {
      setPublicando(false);
    }
  }

  return (
    <div className="grid-duplo">
      <section className="card">
        <h2>Ranking dos investidores</h2>
        {ranking.length === 0 ? (
          <p className="vazio">Sem participantes registrados.</p>
        ) : (
          <div className="tabela">
            <table>
              <thead>
                <tr>
                  <th>#</th>
                  <th>Investidor</th>
                  <th>Tipo</th>
                  <th>Patrimônio</th>
                  <th>Rentab.</th>
                </tr>
              </thead>
              <tbody>
                {ranking.slice(0, 12).map((item) => (
                  <tr
                    key={item.investidor_id}
                    className={item.investidor_id === investidorId ? "destaque-linha" : ""}
                  >
                    <td><strong>{item.posicao}º</strong></td>
                    <td>{item.nome}</td>
                    <td>
                      <span className={item.eh_agente ? "badge agente" : "badge humano"}>
                        {item.eh_agente ? "IA" : "Humano"}
                      </span>
                    </td>
                    <td><strong>{moeda(item.patrimonio_total)}</strong></td>
                    <td
                      className={
                        item.rentabilidade_percentual >= 0 ? "positivo" : "negativo"
                      }
                    >
                      {item.rentabilidade_percentual >= 0 ? "+" : ""}
                      {item.rentabilidade_percentual.toFixed(2)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card">
        <h2>Eventos econômicos e notícias</h2>
        <p className="subtitulo">
          Eventos propagados em tempo real via WebSocket alteram a estratégia dos agentes IA.
        </p>

        <div className="botoes-eventos">
          {EVENTOS_RAPIDOS.map((ev) => (
            <button
              key={ev.titulo}
              type="button"
              className="btn-secundario"
              disabled={publicando}
              onClick={() => dispararEvento(ev)}
            >
              {ev.impacto === "POSITIVO" ? "▲" : "▼"}{" "}
              {ev.ativo_codigo || "MACRO"}: {ev.titulo.slice(0, 32)}...
            </button>
          ))}
        </div>

        {msgEvento && (
          <p className="sucesso" role="status">
            {msgEvento}
          </p>
        )}

        {eventosEconomicos.length === 0 ? (
          <p className="vazio">Nenhum evento econômico publicado ainda.</p>
        ) : (
          <ul className="lista-eventos">
            {eventosEconomicos.slice(0, 6).map((ev) => (
              <li key={ev.id} className={`evento-item ${ev.impacto.toLowerCase()}`}>
                <div className="evento-topo">
                  <strong>{ev.titulo}</strong>
                  <span className="badge">
                    {ev.ativo_codigo || "GLOBAL"} • {ev.impacto}
                  </span>
                </div>
                <p>{ev.descricao}</p>
              </li>
            ))}
          </ul>
        )}
      </section>

      {metricas && (
        <section className="card card-full">
          <h2>Observabilidade e métricas do servidor</h2>
          <div className="grid-metricas">
            <div className="metrica-box">
              <span>Banco de dados</span>
              <strong className={metricas.database === "connected" ? "positivo" : "negativo"}>
                {metricas.database}
              </strong>
            </div>
            <div className="metrica-box">
              <span>Ordens aceitas / rejeitadas</span>
              <strong>
                {metricas.orders.accepted} / {metricas.orders.rejected}
              </strong>
            </div>
            <div className="metrica-box">
              <span>Negociações executadas</span>
              <strong>{metricas.trades.executed}</strong>
            </div>
            <div className="metrica-box">
              <span>Throughput (60s)</span>
              <strong>{metricas.orders.orders_per_second_60s} ord/s</strong>
            </div>
            <div className="metrica-box">
              <span>Latência p50 / p95</span>
              <strong>
                {metricas.orders.latency_ms.p50} / {metricas.orders.latency_ms.p95} ms
              </strong>
            </div>
            <div className="metrica-box">
              <span>Conexões WS / Online</span>
              <strong>
                {metricas.websocket.active_connections} / {metricas.websocket.online_users}
              </strong>
            </div>
            <div className="metrica-box">
              <span>CPU / Memória (API)</span>
              <strong>
                {metricas.system.cpu_percent}% / {metricas.system.memory_mb} MB
              </strong>
            </div>
            <div className="metrica-box">
              <span>Replays idempotentes</span>
              <strong>{metricas.orders.idempotent_hits}</strong>
            </div>
          </div>
        </section>
      )}
    </div>
  );
}
