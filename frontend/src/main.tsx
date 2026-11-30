import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router";
import { NotFoundError } from "./api";
import { Layout } from "./components/Layout";
import { PlayerProvider } from "./components/Player";
import { NotFound } from "./components/ui";
import { Car } from "./pages/Car";
import { Cars } from "./pages/Cars";
import { About } from "./pages/About";
import { Home } from "./pages/Home";
import { People, Person } from "./pages/People";
import { Place, Places } from "./pages/Places";
import "./index.css";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60_000,
      refetchOnWindowFocus: false,
      retry: (count, error) => !(error instanceof NotFoundError) && count < 2,
    },
  },
});

const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: "/", element: <Home /> },
      { path: "/carros", element: <Cars /> },
      { path: "/carros/:id", element: <Car /> },
      { path: "/locais", element: <Places /> },
      { path: "/locais/:id", element: <Place /> },
      { path: "/pessoas", element: <People /> },
      { path: "/pessoas/:id", element: <Person /> },
      { path: "/sobre", element: <About /> },
      { path: "*", element: <NotFound /> },
    ],
  },
]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <PlayerProvider>
        <RouterProvider router={router} />
      </PlayerProvider>
    </QueryClientProvider>
  </StrictMode>,
);
