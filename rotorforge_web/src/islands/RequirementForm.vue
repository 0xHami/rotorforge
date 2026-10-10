<script setup lang="ts">
// The shared requirement form, generated from the RequirementSet JSON schema (WEB-002): labels from the field
// names, help text from the Pydantic descriptions, enums as selects, numeric ranges from the schema, units with
// the imperial equivalent beside metric inputs. Only fields the user sets are written into `fields`; untouched
// fields stay absent so the engine applies its own defaults (and knows reserve_pct was not set).
import { computed } from "vue";

import { FIELD_GROUPS, type FieldSpec, type RequirementSchema } from "../lib/schema";
import { imperialHint } from "../lib/units";

const props = withDefaults(
  defineProps<{
    fields: Record<string, unknown>;
    schema: RequirementSchema;
    exclude?: string[];
    invalid?: Record<string, string>;
    idPrefix?: string;
  }>(),
  { exclude: () => [], invalid: () => ({}), idPrefix: "rf" },
);

const groups = computed(() => {
  const listed = new Set(FIELD_GROUPS.flatMap((g) => g.fields));
  const visible = props.schema.fields.filter((f) => !props.exclude.includes(f.name) && f.kind !== "dict");
  const out = FIELD_GROUPS.map((g) => ({ title: g.title, fields: g.fields.map((n) => props.schema.byName[n]).filter((f): f is FieldSpec => !!f && visible.includes(f)) }));
  const other = visible.filter((f) => !listed.has(f.name));
  if (other.length) out.push({ title: "Other", fields: other });
  return out.filter((g) => g.fields.length);
});

const id = (name: string) => `${props.idPrefix}-${name}`;

function current(name: string): unknown {
  return props.fields[name];
}

function setField(name: string, value: unknown) {
  if (value === undefined || value === null || value === "") delete props.fields[name];
  else props.fields[name] = value;
}

function onNumber(f: FieldSpec, e: Event) {
  const raw = (e.target as HTMLInputElement).value;
  if (raw === "") return setField(f.name, undefined);
  const v = f.kind === "integer" ? parseInt(raw, 10) : parseFloat(raw);
  setField(f.name, Number.isNaN(v) ? undefined : v);
}

function onEnum(f: FieldSpec, e: Event) {
  setField(f.name, (e.target as HTMLSelectElement).value);
}

function onBool(f: FieldSpec, e: Event) {
  setField(f.name, (e.target as HTMLInputElement).checked);
}

function onTriBool(f: FieldSpec, e: Event) {
  const v = (e.target as HTMLSelectElement).value;
  setField(f.name, v === "" ? undefined : v === "true");
}

function sub(name: string): Record<string, unknown> {
  const v = props.fields[name];
  return v && typeof v === "object" ? (v as Record<string, unknown>) : {};
}

function onSubNumber(f: FieldSpec, p: FieldSpec, e: Event) {
  const raw = (e.target as HTMLInputElement).value;
  const obj = { ...sub(f.name) };
  if (raw === "") delete obj[p.name];
  else obj[p.name] = parseFloat(raw);
  setField(f.name, Object.keys(obj).length ? obj : undefined);
}

function onSubBool(f: FieldSpec, p: FieldSpec, e: Event) {
  const obj = { ...sub(f.name) };
  obj[p.name] = (e.target as HTMLInputElement).checked;
  setField(f.name, obj);
}

function hint(f: FieldSpec): string | null {
  const v = current(f.name);
  if (typeof v !== "number" || !f.unit) return null;
  return imperialHint(v, f.unit);
}

function step(f: FieldSpec): string {
  return f.kind === "integer" ? "1" : "any";
}

function minOf(f: FieldSpec): number | undefined {
  if (f.min !== undefined) return f.min;
  if (f.exclusiveMin !== undefined) return f.exclusiveMin;
  return undefined;
}

function defaultText(f: FieldSpec): string {
  if (f.default === null || f.default === undefined) return "engine decides";
  if (typeof f.default === "object") return JSON.stringify(f.default);
  return String(f.default);
}
</script>

<template>
  <div class="space-y-5" data-testid="requirement-form">
    <fieldset v-for="g in groups" :key="g.title" class="rf-card">
      <legend class="px-1 text-sm font-semibold text-slate-700">{{ g.title }}</legend>
      <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <template v-for="f in g.fields" :key="f.name">
          <!-- enums -->
          <div v-if="f.kind === 'enum'">
            <label :for="id(f.name)" class="rf-label">{{ f.label }}</label>
            <select
              :id="id(f.name)"
              class="rf-input"
              :data-testid="`field-${f.name}`"
              :aria-describedby="`${id(f.name)}-help`"
              :aria-invalid="invalid[f.name] ? 'true' : undefined"
              :value="(current(f.name) as string | undefined) ?? (f.nullable ? '' : String(f.default ?? ''))"
              @change="onEnum(f, $event)"
            >
              <option v-if="f.nullable" value="">— engine decides —</option>
              <option v-for="c in f.choices" :key="c" :value="c">{{ c.replace(/_/g, " ") }}</option>
            </select>
            <p :id="`${id(f.name)}-help`" class="rf-help">{{ f.description }}</p>
            <p v-if="invalid[f.name]" class="mt-0.5 text-xs font-medium text-rose-700" role="alert">{{ invalid[f.name] }}</p>
          </div>

          <!-- numbers -->
          <div v-else-if="f.kind === 'number' || f.kind === 'integer'">
            <label :for="id(f.name)" class="rf-label">{{ f.label }}</label>
            <div class="flex items-center gap-2">
              <input
                :id="id(f.name)"
                type="number"
                class="rf-input"
                :data-testid="`field-${f.name}`"
                :aria-describedby="`${id(f.name)}-help`"
                :aria-invalid="invalid[f.name] ? 'true' : undefined"
                :min="minOf(f)"
                :max="f.max"
                :step="step(f)"
                :placeholder="defaultText(f)"
                :value="(current(f.name) as number | undefined) ?? ''"
                @input="onNumber(f, $event)"
              />
              <span v-if="hint(f)" class="shrink-0 text-xs text-slate-500" data-testid="imperial-hint">{{ hint(f) }}</span>
            </div>
            <p :id="`${id(f.name)}-help`" class="rf-help">
              {{ f.description }}
              <span v-if="f.min !== undefined || f.max !== undefined || f.exclusiveMin !== undefined" class="text-slate-400">
                (range {{ f.min ?? (f.exclusiveMin !== undefined ? `> ${f.exclusiveMin}` : "…") }} to {{ f.max ?? "no cap" }})
              </span>
            </p>
            <p v-if="invalid[f.name]" class="mt-0.5 text-xs font-medium text-rose-700" role="alert">{{ invalid[f.name] }}</p>
          </div>

          <!-- booleans: nullable ones are a three-way choice so "engine default" stays possible -->
          <div v-else-if="f.kind === 'boolean' && f.nullable">
            <label :for="id(f.name)" class="rf-label">{{ f.label }}</label>
            <select
              :id="id(f.name)"
              class="rf-input"
              :data-testid="`field-${f.name}`"
              :aria-describedby="`${id(f.name)}-help`"
              :value="current(f.name) === undefined ? '' : String(current(f.name))"
              @change="onTriBool(f, $event)"
            >
              <option value="">— engine default —</option>
              <option value="true">yes</option>
              <option value="false">no</option>
            </select>
            <p :id="`${id(f.name)}-help`" class="rf-help">{{ f.description }}</p>
          </div>
          <div v-else-if="f.kind === 'boolean'" class="flex items-start gap-2 pt-1">
            <input
              :id="id(f.name)"
              type="checkbox"
              class="mt-1 h-4 w-4 rounded border-slate-300"
              :data-testid="`field-${f.name}`"
              :aria-describedby="`${id(f.name)}-help`"
              :checked="(current(f.name) as boolean | undefined) ?? Boolean(f.default)"
              @change="onBool(f, $event)"
            />
            <div>
              <label :for="id(f.name)" class="rf-label">{{ f.label }}</label>
              <p :id="`${id(f.name)}-help`" class="rf-help">{{ f.description }}</p>
            </div>
          </div>

          <!-- nested objects: cargo dimensions, budget scope -->
          <fieldset v-else-if="f.kind === 'object'" class="rounded-md border border-slate-200 p-2 sm:col-span-2" :data-testid="`field-${f.name}`">
            <legend class="px-1 text-sm font-medium text-slate-800">{{ f.label }}</legend>
            <p class="rf-help mb-2">{{ f.description }}</p>
            <div class="grid grid-cols-1 gap-2 sm:grid-cols-3">
              <template v-for="p in f.properties" :key="p.name">
                <div v-if="p.kind === 'boolean'" class="flex items-center gap-2">
                  <input
                    :id="id(`${f.name}-${p.name}`)"
                    type="checkbox"
                    class="h-4 w-4 rounded border-slate-300"
                    :checked="(sub(f.name)[p.name] as boolean | undefined) ?? Boolean(p.default)"
                    @change="onSubBool(f, p, $event)"
                  />
                  <label :for="id(`${f.name}-${p.name}`)" class="rf-label">{{ p.label }}</label>
                </div>
                <div v-else>
                  <label :for="id(`${f.name}-${p.name}`)" class="rf-label">{{ f.name === "cargo_dims" ? `Cargo ${p.name === "l_mm" ? "length" : p.name === "w_mm" ? "width" : "height"} (mm)` : p.label }}</label>
                  <input
                    :id="id(`${f.name}-${p.name}`)"
                    type="number"
                    class="rf-input"
                    step="any"
                    :min="minOf(p)"
                    :value="(sub(f.name)[p.name] as number | undefined) ?? ''"
                    @input="onSubNumber(f, p, $event)"
                  />
                </div>
              </template>
            </div>
          </fieldset>

          <!-- anything else (strings) -->
          <div v-else>
            <label :for="id(f.name)" class="rf-label">{{ f.label }}</label>
            <input
              :id="id(f.name)"
              type="text"
              class="rf-input"
              :data-testid="`field-${f.name}`"
              :aria-describedby="`${id(f.name)}-help`"
              :value="(current(f.name) as string | undefined) ?? ''"
              @input="setField(f.name, ($event.target as HTMLInputElement).value)"
            />
            <p :id="`${id(f.name)}-help`" class="rf-help">{{ f.description }}</p>
          </div>
        </template>
      </div>
    </fieldset>
  </div>
</template>
