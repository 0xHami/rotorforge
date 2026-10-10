import "./build.css";

import ModeLive from "../islands/ModeLive.vue";
import ModeProfiles from "../islands/ModeProfiles.vue";
import { boot } from "../lib/shell";

boot({ ModeProfiles, ModeLive });
