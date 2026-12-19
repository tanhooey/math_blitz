import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import { createBrowserRouter, RouterProvider } from "react-router"
import "./index.css"
import HomePage from "./pages/HomePage.tsx"
import LobbyPage from "./pages/LobbyPage.tsx"
import PlayPage from "./pages/PlayPage.tsx"
import setSessionCookie from "./util_functions/prelobby_load.ts"

const router = createBrowserRouter([
  {
    path: "/",
    element: <HomePage />,
    loader: setSessionCookie,
  },
  {
    path: "/:gameId/play",
    element: <PlayPage />,
    loader: setSessionCookie,
  },
  {
    path: "/:gameId",
    element: <LobbyPage />,
    loader: setSessionCookie,
  },
])

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
)
