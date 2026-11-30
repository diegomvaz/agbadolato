import { Link } from "react-router";
import { useMeta } from "../api";
import { AUTHOR_SITE } from "../components/Layout";
import { useTitle } from "../format";

const STACK = [
  ["Vídeos e áudio", "yt-dlp e ffmpeg"],
  ["Transcrição", "faster-whisper (Whisper large-v3-turbo) rodando na GPU de casa"],
  ["Leitura dos vídeos", "API do Claude (Anthropic), com saída estruturada em JSON"],
  ["Backend", "Python, FastAPI e SQLModel"],
  ["Banco de dados", "PostgreSQL"],
  ["Site", "React, TypeScript, Vite e Tailwind CSS"],
  ["Infraestrutura", "Docker Compose numa VPS com Coolify, e Tailscale entre a VPS e o PC"],
];

export function About() {
  useTitle("Sobre");
  const meta = useMeta();
  return (
    <div className="container-page max-w-3xl pt-10">
      <p className="text-sm font-medium uppercase tracking-[0.2em] text-brass-600">Sobre o projeto</p>
      <h1 className="mt-2 text-4xl font-bold leading-tight">Um projeto de estudo, feito por hobby</h1>

      <div className="mt-6 space-y-4 text-lg leading-relaxed text-stone-700">
        <p>
          Este site foi criado por{" "}
          <a href={AUTHOR_SITE} target="_blank" rel="noopener" className="font-semibold text-ink underline decoration-brass-400 underline-offset-4 hover:text-brass-600">
            Diego Vaz
          </a>
          , programador, como um projeto pessoal para estudar e aprender mais sobre tecnologia. Ele não tem nenhuma
          intenção de lucro: não tem anúncios, não vende nada e não usa cookies nem ferramentas de rastreamento.
        </p>
        <p>
          A ideia nasceu de acompanhar os vlogs do canal{" "}
          <a href={meta.data?.channel_url ?? "https://www.youtube.com/agbadolato"} target="_blank" rel="noopener" className="font-semibold text-ink underline decoration-brass-400 underline-offset-4 hover:text-brass-600">
            AG Badolato
          </a>
          . Cada vídeo traz novidades de vários carros da coleção, e com tantos carros fica difícil lembrar em que pé
          está cada um. O catálogo junta tudo o que foi dito sobre cada carro numa linha do tempo, sempre com a frase
          original e o link para o momento exato do vídeo, para quem quiser assistir.
        </p>
        <p>
          O conteúdo é todo do canal: aqui não há vídeos republicados, só pequenos trechos do que foi dito e os links
          para o YouTube. As informações podem ter erros, porque vêm de transcrição automática; na dúvida, vale o que
          está no vídeo.
        </p>
      </div>

      <h2 className="mt-12 text-2xl font-bold">Como funciona</h2>
      <ol className="mt-4 space-y-3 text-stone-700">
        {[
          "Os vídeos do canal são baixados e transcritos com timestamps.",
          "Uma IA lê cada transcrição e aponta o que foi dito sobre cada carro: restauração, problema, peça trocada, documentação, mudança de local…",
          "Cada sugestão é revisada à mão antes de entrar no catálogo.",
          "O status e o local de cada carro vêm sempre do vídeo mais recente que fala dele.",
        ].map((step, i) => (
          <li key={i} className="flex gap-4">
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-ink font-display font-semibold text-brass-400">{i + 1}</span>
            <span className="pt-1">{step}</span>
          </li>
        ))}
      </ol>

      <h2 className="mt-12 text-2xl font-bold">Tecnologias</h2>
      <dl className="mt-4 divide-y divide-stone-200 overflow-hidden rounded-2xl bg-white ring-1 ring-stone-200">
        {STACK.map(([k, v]) => (
          <div key={k} className="grid gap-1 px-5 py-3 sm:grid-cols-[11rem_1fr]">
            <dt className="text-sm font-medium text-stone-500">{k}</dt>
            <dd className="text-stone-800">{v}</dd>
          </div>
        ))}
      </dl>

      <div className="mt-12 flex flex-col items-start gap-4 rounded-2xl bg-ink p-6 text-stone-300 sm:flex-row sm:items-center">
        <div className="flex-1">
          <p className="font-display text-xl font-semibold text-white">Quer saber mais ou falar comigo?</p>
          <p className="mt-1 text-sm">Outros projetos e contato estão no meu site.</p>
        </div>
        <a href={AUTHOR_SITE} target="_blank" rel="noopener" className="rounded-full bg-brass-500 px-5 py-2.5 font-semibold text-ink hover:bg-brass-400">
          diegovaz.tech →
        </a>
      </div>

      <p className="mt-8 text-sm text-stone-500">
        <Link to="/carros" className="font-medium text-brass-600 hover:underline">
          ← Voltar para a coleção
        </Link>
      </p>
    </div>
  );
}
