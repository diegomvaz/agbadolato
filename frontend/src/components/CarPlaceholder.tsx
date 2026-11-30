/**
 * Ilustração neutra para carros sem foto escolhida: silhueta de um carro antigo de perfil,
 * em traço suave, sobre fundo creme. Com `caption`, mostra "Foto em breve" embaixo.
 */
export function CarPlaceholder({ className = "", caption = false }: { className?: string; caption?: boolean }) {
  return (
    <div
      role="img"
      aria-label="Foto ainda não escolhida"
      className={`relative flex flex-col items-center justify-center overflow-hidden bg-[radial-gradient(ellipse_at_50%_35%,#fbf8f2_0%,#ece5d8_70%,#e2d9c8_100%)] text-stone-400 ${className}`}
    >
      {/* linhas de "piso" bem suaves, para não parecer um espaço vazio */}
      <div className="absolute inset-x-0 bottom-0 h-1/3 bg-[repeating-linear-gradient(90deg,transparent_0_23px,rgba(120,100,70,0.05)_23px_24px)]" aria-hidden />
      <svg
        viewBox="0 0 240 112"
        className={`relative max-w-72 ${caption ? "w-[62%]" : "w-[82%]"}`}
        fill="none"
        stroke="currentColor"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden
      >
        {/* sombra no chão */}
        <ellipse cx="122" cy="101" rx="98" ry="5" fill="rgba(87,70,45,0.10)" stroke="none" />
        {/* carroceria: traseira à esquerda, frente à direita, com os arcos das rodas */}
        <path
          d="M18 84 V74 Q18 63 33 61 L70 57 Q84 38 108 34 H146 Q166 36 184 54 L210 60 Q223 63 223 75 V84 H200 A18 18 0 0 0 164 84 H82 A18 18 0 0 0 46 84 Z"
          fill="rgba(255,255,255,0.65)"
          strokeWidth="2.5"
        />
        {/* janelas */}
        <path d="M80 57 Q91 43 109 41 H125 V57 Z" fill="rgba(214,205,190,0.55)" strokeWidth="2" />
        <path d="M131 41 H146 Q161 43 173 57 H131 Z" fill="rgba(214,205,190,0.55)" strokeWidth="2" />
        {/* friso lateral, maçaneta, farol e lanterna */}
        <path d="M26 70 H215" strokeWidth="1.5" opacity="0.7" />
        <path d="M134 64 H142" strokeWidth="2" />
        <circle cx="215" cy="66" r="3" fill="#d4a64a" stroke="#b8862b" strokeWidth="1.2" />
        <path d="M19 66 H24" stroke="#c2410c" strokeWidth="3" opacity="0.55" />
        {/* para-choques */}
        <path d="M14 82 H24 M216 82 H227" strokeWidth="3" />
        {/* rodas com calota */}
        {[64, 182].map((cx) => (
          <g key={cx}>
            <circle cx={cx} cy="86" r="13" fill="#57534e" stroke="#44403c" strokeWidth="2" />
            <circle cx={cx} cy="86" r="6" fill="#e7e2d9" stroke="#a8a29e" strokeWidth="1.2" />
            <circle cx={cx} cy="86" r="1.6" fill="#a8a29e" stroke="none" />
          </g>
        ))}
      </svg>
      {caption && (
        <span className="relative mt-2 text-[11px] font-medium uppercase tracking-[0.18em] text-stone-400">Foto em breve</span>
      )}
    </div>
  );
}
