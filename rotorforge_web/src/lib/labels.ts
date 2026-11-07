// User-facing labels for machine values (docs/SERVICE.md: sentence case, professional wording, no jargon on the pages).

const CATALOGUE_KINDS: Record<string, string> = {
  sourced: "Sourced catalogue",
  synthetic_fixture: "Synthetic test catalogue",
  injected: "Injected catalogue",
};

export function catalogueKindLabel(kind: string | null | undefined): string {
  if (!kind) return "Catalogue";
  return CATALOGUE_KINDS[kind] ?? kind.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}

/** First letter upper-cased, the rest untouched (identifiers and units keep their spelling). */
export function sentence(text: string | null | undefined): string {
  if (!text) return "";
  return text.charAt(0).toUpperCase() + text.slice(1);
}
