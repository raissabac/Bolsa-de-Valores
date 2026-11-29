function moeda(valor) {
  if (valor == null) return "—";
  return new Intl.NumberFormat("pt-BR", {
    style: "currency",
    currency: "BRL",
  }).format(valor);
}

export default function LivroOfertas({ livros, ativoSelecionado, onSelecionarAtivo }) {
  const livroAtual =
    livros.find((l) => l.ativo_codigo === ativoSelecionado) || livros[0] || null;

  const spread =
    livroAtual && livroAtual.melhor_compra != null && livroAtual.melhor_venda != null
      ? livroAtual.melhor_venda - livroAtual.melhor_compra
      : null;

  return (
    <section className="card">
      <div className="topo-secao">
        <h2>Livro de ofertas (Price-Time Priority)</h2>
        <div className="seletor-ativos">
          {livros.map((livro) => (
            <button
              key={livro.ativo_codigo}
              type="button"
              className={
                livroAtual?.ativo_codigo === livro.ativo_codigo
                  ? "pill ativo"
                  : "pill"
              }
              onClick={() => onSelecionarAtivo(livro.ativo_codigo)}
            >
              {livro.ativo_codigo}
            </button>
          ))}
        </div>
      </div>

      {!livroAtual ? (
        <p>Carregando livro de ofertas...</p>
      ) : (
        <>
          <div className="barra-book">
            <span>
              <strong>{livroAtual.ativo_codigo}</strong> — {livroAtual.nome_empresa}
            </span>
            <span>Último: <strong>{moeda(livroAtual.preco_atual)}</strong></span>
            <span>Melhor Compra: <strong className="positivo">{moeda(livroAtual.melhor_compra)}</strong></span>
            <span>Melhor Venda: <strong className="negativo">{moeda(livroAtual.melhor_venda)}</strong></span>
            {spread != null && (
              <span>Spread: <strong>{moeda(spread)}</strong></span>
            )}
          </div>

          <div className="grid-book">
            <div>
              <h3 className="positivo">Ofertas de Compra (Bids)</h3>
              {livroAtual.compras.length === 0 ? (
                <p className="vazio">Sem ofertas de compra abertas.</p>
              ) : (
                <div className="tabela">
                  <table>
                    <thead>
                      <tr>
                        <th>Seq.</th>
                        <th>Qtd. Restante</th>
                        <th>Preço Limite</th>
                      </tr>
                    </thead>
                    <tbody>
                      {livroAtual.compras.map((item) => (
                        <tr key={item.ordem_id}>
                          <td>#{item.sequencia}</td>
                          <td>{item.quantidade_restante}</td>
                          <td className="positivo"><strong>{moeda(item.preco_limite)}</strong></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div>
              <h3 className="negativo">Ofertas de Venda (Asks)</h3>
              {livroAtual.vendas.length === 0 ? (
                <p className="vazio">Sem ofertas de venda abertas.</p>
              ) : (
                <div className="tabela">
                  <table>
                    <thead>
                      <tr>
                        <th>Seq.</th>
                        <th>Qtd. Restante</th>
                        <th>Preço Limite</th>
                      </tr>
                    </thead>
                    <tbody>
                      {livroAtual.vendas.map((item) => (
                        <tr key={item.ordem_id}>
                          <td>#{item.sequencia}</td>
                          <td>{item.quantidade_restante}</td>
                          <td className="negativo"><strong>{moeda(item.preco_limite)}</strong></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </section>
  );
}
