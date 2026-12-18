import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/baloo-2/wght.css";
import "@fontsource-variable/figtree/wght.css";
import "@fontsource/spline-sans-mono/latin-400.css";
import "@fontsource/spline-sans-mono/latin-600.css";
import "./styles/base.css";
import "./styles/parts.css";
import "./styles/screens.css";
import "./styles/door.css";
import "./styles/motion.css";
import App from "./App";

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
