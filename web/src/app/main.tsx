// What starts Friday's pages in its iPhone app (`vite build --mode phone`, iPhone/pages.sh).

import { QueryClient } from "@tanstack/react-query"
import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import { READS, setWire } from "@/api/wire"
import { applyLook, loadLook } from "@/theme/look"
import "../styles"
import "./app.css"
import { PhonePages } from "./Pages"
import { throughTheApp } from "./wire"

setWire(throughTheApp)
applyLook(loadLook())
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <PhonePages client={new QueryClient({ defaultOptions: { queries: { ...READS, refetchOnWindowFocus: false } } })} />
  </StrictMode>,
)
