// The workshop page (WSH-013) and the Designs / Contractors placeholders share this entry; the placeholders mount
// only the nav islands.
import "./workshop.css";

import Workshop from "../islands/Workshop.vue";
import { boot } from "../lib/shell";

boot({ Workshop });
