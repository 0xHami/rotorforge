import "./build.css";

import ModeChat from "../islands/ModeChat.vue";
import ModeLive from "../islands/ModeLive.vue";
import ModeProfiles from "../islands/ModeProfiles.vue";
import { boot } from "../lib/shell";

boot({ ModeProfiles, ModeLive, ModeChat });
