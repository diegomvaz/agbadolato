import { createContext, useContext, type ReactNode } from "react";

/**
 * Para onde os componentes compartilhados (cartões, linha do tempo, selos) apontam.
 * O site público usa /carros, /locais e /pessoas; o admin usa /cars, /warehouses e /people.
 */
export interface Links {
  car: (id: number) => string;
  place: (id: number) => string;
  person: (id: number) => string;
}

export const PUBLIC_LINKS: Links = {
  car: (id) => `/carros/${id}`,
  place: (id) => `/locais/${id}`,
  person: (id) => `/pessoas/${id}`,
};

const LinksContext = createContext<Links>(PUBLIC_LINKS);

export function LinksProvider({ links, children }: { links: Links; children: ReactNode }) {
  return <LinksContext.Provider value={links}>{children}</LinksContext.Provider>;
}

export const useLinks = () => useContext(LinksContext);
