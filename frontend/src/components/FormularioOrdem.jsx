import { useRef, useState } from "react";
import { enviarOrdem } from "../services/api.js";

function gerarChaveIdempotencia() {
  if (typeof crypto !== "undefined" && crypto.randomUUID) {
    return `hb-${crypto.randomUUID().slice(0, 16)}`;
  }
  return `hb-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`;
}

function moeda(valor) {
  return new Intl.NumberFormat("pt-BR", {
    style: "currency",
    currency: "BRL",
  }).format(valor);
}

export default function FormularioOrdem({
  ativos,
  token,
  atualizando,
  onProcessada,
}) {
  const [codigo, setCodigo] = useState("");
  const [operacao, setOperacao] = useState("COMPRA");
  const [quantidade, setQuantidade] = useState("");
  const [preco, setPreco] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState("");
  const [confirmacao, setConfirmacao] = useState("");
  const idempotencyKeyRef = useRef(gerarChaveIdempotencia());

  const ativoSelecionado = codigo || ativos[0]?.codigo || "";
  const ativoObj = ativos.find((a) => a.codigo === ativoSelecionado);
  const qtdNum = Number(quantidade);
  const precoNum = Number(preco);
  const totalEstimado =
    Number.isFinite(qtdNum) && qtdNum > 0 && Number.isFinite(precoNum) && precoNum > 0
      ? qtdNum * precoNum
      : 0;

  function alterarCampo(setter) {
    return (event) => {
      setter(event.target.value);
      // Nova intenção de ordem gera nova chave idempotente
      idempotencyKeyRef.current = gerarChaveIdempotencia();
    };
  }

  async function enviar(event) {
    event.preventDefault();
    setErro("");
    setConfirmacao("");
    setEnviando(true);

    try {
      const resposta = await enviarOrdem(token, {
        ativo_codigo: ativoSelecionado,
        tipo_operacao: operacao,
        quantidade: Number(quantidade),
        preco_limite: Number(preco),
        client_order_id: idempotencyKeyRef.current,
      });

      const tradesInfo =
        resposta.negociacoes?.length > 0
          ? ` Trades executados: ${resposta.negociacoes.length}.`
          : "";
      setConfirmacao(
        `Ordem #${resposta.ordem_id} (${resposta.status}) — ${resposta.mensagem}${tradesInfo}`,
      );
      setQuantidade("");
      setPreco("");
      idempotencyKeyRef.current = gerarChaveIdempotencia();
      onProcessada(resposta);
    } catch (error) {
      // Se for erro de rede, preserva idempotencyKeyRef para retry seguro sem duplicação!
      if (!error.isNetworkError) {
        idempotencyKeyRef.current = gerarChaveIdempotencia();
      }
      setErro(error.message);
    } finally {
      setEnviando(false);
    }
  }

  return (
    <section className="card">
      <h2>Enviar ordem limitada</h2>
      <p className="subtitulo">
        Compras reservam saldo até o preço limite; vendas reservam ações disponíveis.
        {ativoObj && (
          <>
            {" "}
            Cotação atual de <strong>{ativoObj.codigo}</strong>:{" "}
            <strong>{moeda(ativoObj.preco_atual)}</strong>.
          </>
        )}
      </p>

      <form onSubmit={enviar} className="form-grid">
        <div>
          <label htmlFor="ativo">Ativo</label>
          <select
            id="ativo"
            required
            value={ativoSelecionado}
            onChange={alterarCampo(setCodigo)}
          >
            {ativos.map((ativo) => (
              <option key={ativo.codigo} value={ativo.codigo}>
                {ativo.codigo} — {ativo.nome_empresa} ({moeda(ativo.preco_atual)})
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="operacao">Operação</label>
          <select
            id="operacao"
            value={operacao}
            onChange={alterarCampo(setOperacao)}
          >
            <option value="COMPRA">Compra</option>
            <option value="VENDA">Venda</option>
          </select>
        </div>

        <div>
          <label htmlFor="quantidade">Quantidade</label>
          <input
            id="quantidade"
            type="number"
            min="1"
            step="1"
            required
            value={quantidade}
            onChange={alterarCampo(setQuantidade)}
          />
        </div>

        <div>
          <label htmlFor="preco">Preço limite (R$)</label>
          <input
            id="preco"
            type="number"
            min="0.01"
            step="0.01"
            required
            value={preco}
            onChange={alterarCampo(setPreco)}
          />
        </div>

        <div className="form-rodape">
          <span className="estimativa">
            {totalEstimado > 0
              ? `Valor total limite: ${moeda(totalEstimado)}`
              : "Preencha quantidade e preço para calcular o valor."}
          </span>
          <button
            type="submit"
            disabled={enviando || atualizando || !ativoSelecionado}
          >
            {enviando ? "Processando..." : `Enviar ${operacao === "COMPRA" ? "Compra" : "Venda"}`}
          </button>
        </div>

        {erro && (
          <p className="erro form-alerta" role="alert">
            {erro}
          </p>
        )}

        {confirmacao && (
          <p className="sucesso form-alerta" role="status">
            {confirmacao}
          </p>
        )}
      </form>
    </section>
  );
}
