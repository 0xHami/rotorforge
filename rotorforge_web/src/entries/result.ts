import "./result.css";

import Confidence from "../islands/Confidence.vue";
import MarginsSection from "../islands/MarginsSection.vue";
import Outputs from "../islands/Outputs.vue";
import PartsTable from "../islands/PartsTable.vue";
import Performance from "../islands/Performance.vue";
import Proofs from "../islands/Proofs.vue";
import ResultHeader from "../islands/ResultHeader.vue";
import Visual3D from "../islands/Visual3D.vue";
import { boot } from "../lib/shell";

boot({ ResultHeader, PartsTable, Proofs, Performance, Confidence, Visual3D, Outputs, MarginsSection });
