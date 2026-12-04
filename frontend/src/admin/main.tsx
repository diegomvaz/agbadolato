import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router";
import { NotFoundError } from "../api";
import { PlayerProvider } from "../components/Player";
import { LinksProvider, type Links } from "../links";
import { AdminLayout } from "./components/Layout";
import { AdminNotFound } from "./components/States";
import { FeedbackProvider } from "./feedback";
import { Backup } from "./pages/Backup";
import { Car } from "./pages/Car";
import { CarNew } from "./pages/CarNew";
import { Cars } from "./pages/Cars";
import { Jobs } from "./pages/Jobs";
import { People, Person } from "./pages/People";
import { Review } from "./pages/Review";
import { ReviewList } from "./pages/ReviewList";
import { Video } from "./pages/Video";
import { Videos } from "./pages/Videos";
import { Warehouse, Warehouses } from "./pages/Warehouses";
import "../index.css";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      refetchOnWindowFocus: false,
      retry: (count, error) => !(error instanceof NotFoundError) && count < 1,
    },
  },
});

// os componentes compartilhados com o site público apontam para as rotas do admin
const ADMIN_LINKS: Links = {
  car: (id) => `/cars/${id}`,
  place: (id) => `/warehouses/${id}`,
  person: (id) => `/people/${id}`,
};

// mesmas URLs do admin antigo (HTMX), para os favoritos continuarem valendo
const router = createBrowserRouter([
  {
    element: <AdminLayout />,
    children: [
      { path: "/", element: <Videos /> },
      { path: "/videos/:yid", element: <Video /> },
      { path: "/jobs", element: <Jobs /> },
      { path: "/review", element: <ReviewList /> },
      { path: "/review/:yid", element: <Review /> },
      { path: "/backup", element: <Backup /> },
      { path: "/cars", element: <Cars /> },
      { path: "/cars/new", element: <CarNew /> },
      { path: "/cars/:id", element: <Car /> },
      { path: "/warehouses", element: <Warehouses /> },
      { path: "/warehouses/:id", element: <Warehouse /> },
      { path: "/people", element: <People /> },
      { path: "/people/:id", element: <Person /> },
      { path: "*", element: <AdminNotFound /> },
    ],
  },
]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <FeedbackProvider>
        <LinksProvider links={ADMIN_LINKS}>
          <PlayerProvider>
            <RouterProvider router={router} />
          </PlayerProvider>
        </LinksProvider>
      </FeedbackProvider>
    </QueryClientProvider>
  </StrictMode>,
);
