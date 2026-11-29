import { useState } from "react";

function moeda(valor) {
  return new Intl.NumberFormat("pt-BR", {
    style: "currency",
    currency: "BRL",
  }).format(valor);
}

function hora(iso) {
  if (!iso) return "—";
  try {
    return new Date(`${iso}Z`).toLocaleTimeString("pt-BR");
  } catch {
    return iso;
  }
}

export default function HistoricoNegociacoes({ negociacoesMercado, minhasNegociacoes }) {
  const [aba, setAba] = useState("mercado");
  const lista = aba === "minhas" ? minhasNegociacoes : negociacoesMercado;

  return (
    <section className="card">
      <div className="topo-secao">
        <h2>Histórico de negociações (Trades)</h2>
        <div className="seletor-ativos">
          <button
            type="button"
            className={aba === "mercado" ? "pill ativo" : "pill"}
            onClick={() => setAba("mercado")}
          >
            Mercado ({negociacoesMercado.length})
          </button>
          <button
            type="button"
            className={aba === "minhas" ? "pill ativo" : "pill"}
            onClick={() => setAba("minhas")}
          >
            Minhas ({minhasNegociacoes.length})
          </button>
        </div>
      </div>

      {lista.length === 0 ? (
        <p className="vazio">Nenhuma negociação executada ainda.</p>
      ) : (
        <div className="tabela">
          <table>
            <thead>
              <tr>
                <th>ID</th>
                <th>Hora</th>
                <th>Ativo</th>
                <th>Qtd.</th>
                <th>Preço Exec.</th>
                <th>Total</th>
                <th>Comprador</th>
                <th>Vendedor</th>
              </tr>
            </thead>
            <tbody>
              {lista.slice(0, 20).map((trade) => (
                <tr key={trade.negociacao_id}>
                  <td>#{trade.negociacao_id}</td>
                  <td>{hora(trade.data_execucao)}</td>
                  <td><strong>{trade.ativo_codigo}</strong></td>
                  <td>{trade.quantidade}</td>
                  <td>{moeda(trade.preco_execucao)}</td>
                  <td><strong>{moeda(trade.valor_total)}</strong></td>
                  <td>{trade.comprador_nome}</td>
                  <td>{trade.vendedor_nome}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
