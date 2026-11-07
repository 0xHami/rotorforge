// Island mounter (docs/SERVICE.md, WEB-001). A page is server-rendered HTML; every element with data-island="Name"
// gets the Vue component registered under that name mounted on it, with data-props (JSON) as its props.
// The host element keeps its attributes and gains data-mounted="true" once the component is up.
import { createApp, type Component } from "vue";

export type IslandRegistry = Record<string, Component>;

export function mountIslands(registry: IslandRegistry, root: ParentNode = document): number {
  let mounted = 0;
  root.querySelectorAll<HTMLElement>("[data-island]").forEach((el) => {
    if (el.dataset.mounted === "true") return;
    const name = el.dataset.island ?? "";
    const component = registry[name];
    if (!component) {
      console.warn(`[rotorforge] no island registered for "${name}" on this page`);
      return;
    }
    let props: Record<string, unknown> = {};
    const raw = el.dataset.props;
    if (raw) {
      try {
        props = JSON.parse(raw) as Record<string, unknown>;
      } catch (e) {
        console.error(`[rotorforge] bad data-props on island "${name}":`, e);
      }
    }
    const app = createApp(component, props);
    app.config.errorHandler = (err) => console.error(`[rotorforge] island "${name}" failed:`, err);
    app.mount(el);
    el.dataset.mounted = "true";
    mounted += 1;
  });
  return mounted;
}
