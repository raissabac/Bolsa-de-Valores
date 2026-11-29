import { useState } from "react";
import { login, register } from "../services/api.js";

const CONTAS_DEMO = [
  { label: "Ana (com ações ORAT/BAC)", email: "ana@email.com", senha: "ana123" },
  { label: "Bruno (R$ 10.000, sem ações)", email: "bruno@email.com", senha: "bruno123" },
  { label: "Carlos (com ORAT/LISB)", email: "carlos@email.com", senha: "123456" },
  { label: "Diana (com BAC/LISB)", email: "diana@email.com", senha: "123456" },
];

export default function Login({ onEntrar }) {
  const [modo, setModo] = useState("login");
  const [nome, setNome] = useState("");
  const [email, setEmail] = useState("");
  const [senha, setSenha] = useState("");
  const [erro, setErro] = useState("");
  const [enviando, setEnviando] = useState(false);

  async function submeter(event) {
    event.preventDefault();
    setErro("");
    setEnviando(true);

    try {
      const sessao =
        modo === "cadastro"
          ? await register(nome.trim(), email.trim(), senha)
          : await login(email.trim(), senha);

      if (!sessao.access_token || !sessao.investidor) {
        throw new Error("O servidor retornou uma sessão incompleta.");
      }

      onEntrar(sessao);
    } catch (error) {
      setErro(error.message);
    } finally {
      setEnviando(false);
    }
  }

  return (
    <main className="login">
      <h1>Bolsa de Valores — Home Broker</h1>
      <p className="subtitulo">
        Simulador distribuído de negociação em tempo real (COMP0470 — UFS)
      </p>

      <div className="abas-login" role="tablist">
        <button
          type="button"
          role="tab"
          aria-selected={modo === "login"}
          className={modo === "login" ? "aba ativa" : "aba"}
          onClick={() => {
            setModo("login");
            setErro("");
          }}
        >
          Entrar
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={modo === "cadastro"}
          className={modo === "cadastro" ? "aba ativa" : "aba"}
          onClick={() => {
            setModo("cadastro");
            setErro("");
          }}
        >
          Criar conta
        </button>
      </div>

      <form onSubmit={submeter}>
        {modo === "cadastro" && (
          <>
            <label htmlFor="nome">Nome completo</label>
            <input
              id="nome"
              type="text"
              minLength={2}
              required
              value={nome}
              onChange={(event) => setNome(event.target.value)}
            />
          </>
        )}

        <label htmlFor="email">E-mail</label>
        <input
          id="email"
          type="email"
          autoComplete="username"
          required
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />

        <label htmlFor="senha">Senha</label>
        <input
          id="senha"
          type="password"
          autoComplete={modo === "cadastro" ? "new-password" : "current-password"}
          minLength={4}
          required
          value={senha}
          onChange={(event) => setSenha(event.target.value)}
        />

        <button type="submit" disabled={enviando}>
          {enviando
            ? "Processando..."
            : modo === "cadastro"
              ? "Cadastrar e receber R$ 10.000,00"
              : "Entrar no mercado"}
        </button>

        {erro && (
          <p className="erro" role="alert">
            {erro}
          </p>
        )}
      </form>

      {modo === "login" && (
        <div className="contas-demo">
          <p className="rotulo-pequeno">Contas de demonstração (clique para preencher):</p>
          <div className="lista-demo">
            {CONTAS_DEMO.map((conta) => (
              <button
                key={conta.email}
                type="button"
                className="btn-secundario"
                onClick={() => {
                  setEmail(conta.email);
                  setSenha(conta.senha);
                  setErro("");
                }}
              >
                {conta.label}
              </button>
            ))}
          </div>
        </div>
      )}
    </main>
  );
}
