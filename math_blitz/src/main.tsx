import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import PreLobby from './PreLobby.tsx'
import Lobby from './Lobby.tsx'
import Game from './Game.tsx'
import { createBrowserRouter, RouterProvider } from "react-router";
import setSessionCookie from './util_functions/prelobby_load.ts';

const router = createBrowserRouter([
  {
    path: "/",
    element: <PreLobby/>,
    loader: setSessionCookie
  },
  {
    path: "/:gameId/play",
    element: <Game/>,
    loader: setSessionCookie
  },
  {
    path: "/:gameId",
    element: <Lobby/>,
    loader: setSessionCookie
  }
])
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <RouterProvider router={router}/>
  </StrictMode>
)
