import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { Orb } from "./Orb";
import "./styles.css";

const isOrb = location.hash === "#orb";
document.documentElement.classList.toggle("orb-window", isOrb);

const root = document.getElementById("root");
if (!root) throw new Error("missing #root");
createRoot(root).render(<StrictMode>{isOrb ? <Orb /> : <App />}</StrictMode>);
