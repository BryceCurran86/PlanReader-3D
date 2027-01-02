import React from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { PartInspector } from "./PartInspector";
import { sayOnSigns, setRegion } from "./region";
import "./style.css";

setRegion(localStorage.getItem("planreader-country"));
sayOnSigns();

const target = document.getElementById("root");
if (!target) throw new Error("Missing PlanReader root");
createRoot(target).render(
  <React.StrictMode>
    <App />
    <PartInspector />
  </React.StrictMode>
);
