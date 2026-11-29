function moeda(valor) {
  if (valor == null) return "—";
  return new Intl.NumberFormat("pt-BR", {
    style: "currency",
    currency: "BRL",
  }).format(valor);
}

export default function AtividadeMercado({ eventosWs }) {
  return (
    <section className="card">
      <h2>Feed em tempo real (WebSocket sequenciado)</h2>
      <p className="subtitulo">
        Cada evento recebe um número de sequência monotônico do servidor para evitar atualizações fora de ordem.
      </p>

      {eventosWs.length === 0 ? (
        <p className="vazio">Aguardando eventos do mercado em tempo real...</p>
      ) : (
        <div className="tabela">
          <table>
            <thead>
              <tr>
                <th>Seq. WS</th>
                <th>Evento</th>
                <th>Resumo</th>
              </tr>
            </thead>
            <tbody>
              {eventosWs.slice(0, 15).map((item) => (
                <tr key={`${item.sequencia_evento}-${item.evento}`}>
                  <td>#{item.sequencia_evento}</td>
                  <td>
                    <span className="badge">{item.evento}</span>
                  </td>
                  <td>
                    {item.evento === "TRADE_EXECUTED" && (
                      <>
                        Trade #{item.dados.negociacao_id}: <strong>{item.dados.quantidade} {item.dados.ativo_codigo}</strong> a{" "}
                        <strong>{moeda(item.dados.preco_execucao)}</strong> (Total {moeda(item.dados.valor_total)})
                      </>
                    )}
                    {item.evento === "NOVA_ORDEM" && (
                      <>
                        Ordem #{item.dados.ordem_id} ({item.dados.tipo_operacao}): {item.dados.quantidade}{" "}
                        <strong>{item.dados.ativo_codigo}</strong> a {moeda(item.dados.preco_limite)} — {item.dados.status}
                      </>
                    )}
                    {item.evento === "ORDEM_CANCELADA" && (
                      <>
                        Ordem #{item.dados.ordem_id} ({item.dados.ativo_codigo}) cancelada e reserva devolvida.
                      </>
                    )}
                    {item.evento === "ECONOMIC_EVENT" && (
                      <>
                        <strong>{item.dados.titulo}</strong> ({item.dados.ativo_codigo || "GLOBAL"} — {item.dados.impacto})
                      </>
                    )}
                    {item.evento === "MARKET_UPDATED" && (
                      <>
                        Cotação {item.dados.ativo_codigo}: {moeda(item.dados.preco_atual)} (Vol. {item.dados.volume_negociado})
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
