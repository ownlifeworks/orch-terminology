# 06. Notation metadata for articulations and variants

Status: draft, 2026-12-09. Nothing implemented. Scope: `orch-terminology` data, schema, validation and `orch.db`. Consumers (NTD Engine map export and import, NTD Detector, website) are described as possible later uses only. Related: `01-orchestral-terminology-articulation-variant-guidelines.md`, `04-codex-build-sqlite-from-json.md`, `TERMINOLOGY-SYNC.md`; NTD Engine `ArticulationMapExport`, `ArticulationMapImport`, spec 37 (Dorico import).

## 1. Goal

Each canonical articulation and variant can say how it is **notated**: which marks a score shows on the note (staccato dot, accent, up-bow, tremolo slashes) and which technique instruction stands above it ("pizz.", "con sord.", "sul pont.").

This is metadata only. Step 1 adds the field, its validation and its place in `orch.db`, and fills it for the clear-cut entries. What applications do with it comes later, and maybe never. The step must stand on its own: optional, additive, and invisible to every consumer that does not read it.

## 2. Background

DAW articulation maps (Cubase expression maps, Logic articulation sets, Studio Pro sound variations, Digital Performer articulation maps, Dorico expression maps) let the user attach a notation symbol to each entry. The DAW's score editor draws it, and its MusicXML export writes it. NTD Engine is a MIDI effect and never writes MusicXML itself. It does write those maps ("Export Articulations As"), and today they carry no symbols (DP's `symbols` is written empty).

Three layers are involved. They should stay apart:

| Layer | What | Where |
|---|---|---|
| 1. Meaning | "Marcato is notated as a strong accent" | this spec: `orch-terminology` |
| 2. DAW symbol IDs | Each DAW's own palette and numbering for the same mark | each consumer's exporter, later |
| 3. Drawing | Glyphs in an application's UI | optional, later (for example a SMuFL font such as Bravura, SIL OFL) |

This spec covers layer 1 only.

## 3. Non-goals

- No application changes. NTD Engine, NTD Detector and the website keep working unchanged.
- No DAW symbol tables (layer 2) and no glyph rendering (layer 3).
- No per-library or per-instrument overrides. Notation belongs to the canonical articulation or variant. A library that notates a patch differently is not a case for this data.
- No invented notation. An entry without an established mark or instruction gets no `notation` (section 6).
- Spanners (slur, glissando line, hairpins) are not per-note marks and are not in step 1 (open decision 11.2).

## 4. Data model

An optional `notation` object on entries in `data/articulations.json` and `data/variants.json`:

```json
{
  "id": "marcato",
  "name": "Marcato",
  "aliases": ["marcato"],
  "notation": { "marks": ["strong-accent"] }
}
```

| Property | Type | Meaning |
|---|---|---|
| `marks` | array of strings, unique, in order | Per-note marks, by MusicXML element name from the allowed list (section 5). Order is the order an exporter writes them in. |
| `text` | string | Technique instruction shown above the staff, as conventionally abbreviated ("pizz.", "con sord.", "sul pont."). |
| `revertText` | string | The instruction that cancels `text` ("arco", "senza sord.", "ord."). Only with `text`. Open decision 11.4. |
| `tremolo` | `"single"` with `"strokes"` 1-4, or `"unmeasured"` | Only when `marks` contains `tremolo`. `unmeasured` is MusicXML's three-stroke unmeasured tremolo. |

At least one of `marks` and `text` must be present. Everything else is rejected by the schema, so the vocabulary cannot drift.

Examples:

```json
{ "id": "pizzicato",  "notation": { "text": "pizz.", "revertText": "arco" } }
{ "id": "tremolo",    "notation": { "marks": ["tremolo"], "tremolo": "unmeasured" } }
{ "id": "bartok",     "notation": { "marks": ["snap-pizzicato"] } }
{ "id": "con-sordino","notation": { "text": "con sord.", "revertText": "senza sord." } }
```

## 5. Vocabulary: MusicXML element names

Marks use MusicXML 4.0 element names. They are a neutral, documented standard, every notation program reads them, and each name tells an exporter which MusicXML parent it belongs to. The allowed list, grouped by parent:

| MusicXML parent | Allowed marks |
|---|---|
| `articulations` | `accent`, `strong-accent`, `staccato`, `tenuto`, `detached-legato`, `staccatissimo`, `spiccato`, `stress`, `unstress`, `soft-accent`, `scoop`, `plop`, `doit`, `falloff`, `breath-mark` |
| `technical` | `up-bow`, `down-bow`, `harmonic`, `open-string`, `snap-pizzicato`, `stopped`, `open`, `half-muted`, `harmon-mute`, `double-tongue`, `triple-tongue`, `smear`, `brass-bend`, `flip` |
| `ornaments` | `trill-mark`, `mordent`, `inverted-mordent`, `turn`, `shake`, `tremolo` |
| `dynamics` | `sf`, `sfz`, `sffz`, `fp`, `sfp`, `fz`, `rf` |
| `notations` | `arpeggiate`, `fermata` |

The list lives in one place (`schema/entity.schema.json` as an enum, mirrored by `tools/validate_terminology.py`). Extending it later is a schema change, not a data edit.

This is the one choice that is expensive to change once values are filled in (open decision 11.1).

## 6. What gets no notation

Leave `notation` out when there is no established per-note mark or instruction, rather than approximating one:

- Duration and category words: `long`, `sustains`, `shorts`, `natural`, `universal`, `performance`, `various`.
- Content and phrase types: `runs`, `ostinato`, `phrase`, `chords`, `clusters`, `textures`, `risers`, `effects`, `swells`, `arpeggio` figures, `trill-figure`, `quarter-notes`, `tuplet`.
- Sound design and percussion hit types: `stabs`, `shepard-tones`, `hits`, `crash`, `hits-damped` and similar.
- Spanner articulations (`legato`, `glissando`, `crescendo`, `decrescendo`, `hairpin`): see open decision 11.2.
- Variants describing tone, mixing, intervals, figures, vowels, beaters and mics (`soft`, `bold`, `perfect-5th`, `ooh`, `hard-mallets`, `tight`).

"No notation" is a statement, not missing work: a consumer treats it as "no symbol".

## 7. Combining articulation and variant

A profile's notation is its articulation's notation plus its variant's:

1. Marks: the articulation's, then the variant's that are not already present.
2. Text: both, articulation first, joined by a space ("pizz. con sord."). Same for `revertText`.
3. `tremolo` details: the variant's wins if both set it.

Articulations and variants sometimes share a name (`staccato`, `spiccato`, `legato`, `tremolo`, `con-sordino`, `flautando`, `sforzando`, `harmonic`). They should carry identical notation, which rule 1 then deduplicates. The validator checks that pairs with the same ID agree.

Step 1 defines these rules. Applying them is the consumer's job; `orch.db` stores each entry's own notation only.

## 8. Initial values

Step 1 fills only clear-cut entries. Judgement calls are listed separately for review and stay empty until decided.

### 8.1 Articulations, clear-cut

| ID | `marks` | `text` / `revertText` | Notes |
|---|---|---|---|
| `staccato` | `staccato` | | |
| `staccatissimo` | `staccatissimo` | | |
| `tenuto` | `tenuto` | | |
| `portato` | `detached-legato` | | |
| `accent` | `accent` | | |
| `marcato` | `strong-accent` | | |
| `sforzando` | `sfz` | | |
| `sforzatissimo` | `sffz` | | |
| `fortepiano` | `fp` | | |
| `pizzicato` | | `pizz.` / `arco` | |
| `bartok` | `snap-pizzicato` | | |
| `col-legno` | | `col legno` / `arco` | |
| `harmonics`, `flageolet` | `harmonic` | | |
| `tremolo` | `tremolo` (`unmeasured`) | | |
| `trills` | `trill-mark` | | |
| `mordent` | `mordent` | | |
| `double-tongue` | `double-tongue` | | |
| `triple-tongue` | `triple-tongue` | | |
| `falls` | `falloff` | | |
| `con-sordino` | | `con sord.` / `senza sord.` | |
| `flautando` | | `flaut.` / `ord.` | |

### 8.2 Variants, clear-cut

| ID | `marks` | `text` / `revertText` |
|---|---|---|
| `staccato` | `staccato` | |
| `spiccato` | see 8.3 | |
| `tremolo` | `tremolo` (`unmeasured`) | |
| `sforzando` | `sfz` | |
| `harmonic` | `harmonic` | |
| `con-sordino` | | `con sord.` / `senza sord.` |
| `senza-sordino` | | `senza sord.` |
| `sul-ponticello` | | `sul pont.` / `ord.` |
| `sul-tasto` | | `sul tasto` / `ord.` |
| `flautando` | | `flaut.` / `ord.` |
| `non-vibrato` | | `non vib.` / `vib.` |
| `molto-vibrato` | | `molto vib.` / `ord.` |
| `bells-up` | | `bells up` / `ord.` |
| `cuivre` | | `cuivré` / `ord.` |
| `harmon-mute` | `harmon-mute` | |
| `straight-mute`, `cup-mute`, `bucket-mute`, `plunger-mute` | | `straight mute` etc. / `open` |
| `open` | `open` | |

### 8.3 Judgement calls (review before filling)

| ID | Question |
|---|---|
| `spiccato` (art. and variant) | MusicXML `spiccato` is a wedge, while string parts usually write dots plus "spicc.". `staccato` + text `spicc.`, or `spiccato`? |
| `spiccatissimo` | Same question. |
| `martele` | `strong-accent`, `accent`, or text "martelé"? |
| `detache` (art. and variant) | Usually unmarked, sometimes "détaché". Text or nothing? |
| `legato` (art. and variant), `slurred` | Slur spanner: nothing in step 1, or a spanner property (11.2)? |
| `glissando`, `glissandi`, `portamento` | Spanner (11.2), or text "gliss." / "port."? |
| `flutter` | `tremolo` (`unmeasured`) with text "flz."? |
| `rolls`, `long-rolls`, `roll-hard`, `roll-soft` (percussion) | `tremolo` (`unmeasured`)? |
| `muted`, `hand-muted` (horn) | `stopped`, or text "muted"? |
| `ricochet`, `jet-whistles`, `multiphonics`, `rips`, `bisbigliando`, `repetitions` | Text, or nothing? |
| `secco`, `arc`, `glancing-attack`, `scraped` | Text, or nothing? |
| `crescendo`, `decrescendo`, `swells` | Hairpin spanner (11.2), or nothing? |

## 9. Schema, validation and `orch.db`

**JSON Schema** (`schema/entity.schema.json`): optional `notation` object with `additionalProperties: false`, `marks` as an enum array (section 5), `text` and `revertText` as non-empty strings, `tremolo` as an enum with `strokes` 1-4 for `single`; at least one of `marks` and `text`; `revertText` only with `text`; `tremolo` only when `marks` contains `tremolo`. Allowed only on articulation and variant files (`validate_terminology.py` rejects it on vendors, libraries and instruments).

**Validation** (`tools/validate_terminology.py`): the schema rules, plus that articulation and variant entries sharing an ID have the same notation (section 7).

**SQLite** (`tools/build_sqlite.py`): two new tables. Existing tables stay unchanged, so readers that do not know them are unaffected.

```sql
CREATE TABLE notation (
    entity_kind TEXT NOT NULL CHECK (entity_kind IN ('articulation', 'variant')),
    entity_id TEXT NOT NULL,
    text TEXT,
    revert_text TEXT,
    tremolo_type TEXT,
    tremolo_strokes INTEGER,
    PRIMARY KEY (entity_kind, entity_id)
);

CREATE TABLE notation_marks (
    entity_kind TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    mark TEXT NOT NULL,
    sort_order INTEGER NOT NULL,
    PRIMARY KEY (entity_kind, entity_id, mark),
    FOREIGN KEY (entity_kind, entity_id) REFERENCES notation(entity_kind, entity_id)
);
```

A `notation_mark_groups(mark, parent)` table with the section 5 list lets consumers find each mark's MusicXML parent without hard-coding it. `schema_info` gains `notation_version = 1`.

**Versions:** `schemaVersion` stays 1, because the field is optional and every existing file stays valid. `dataVersion` gets a minor bump. Consumers that check `orch.db` compatibility (NTD Engine's daily manifest check) must treat added tables as compatible; verify this before release (section 10, N1).

**Python resolver** (`orch_terminology`): exposes `notation` on resolved articulations and variants when present, plus a helper that combines an articulation and variant by section 7.

**Tests:** schema accept/reject cases, the shared-ID agreement rule, the SQLite round trip, and the combine helper.

## 10. Milestones

| | Content | Repositories |
|---|---|---|
| N1 | Schema, validation, SQLite tables, resolver, tests; values for 8.1 and 8.2; sync of every consumer copy of `orch.db` and the website mirror per `TERMINOLOGY-SYNC.md`, verifying each consumer still loads the database | `orch-terminology`, consumer mirrors |
| N2 | Decide the 8.3 judgement calls and fill them | `orch-terminology` |
| Later, optional | NTD Engine: write symbols in exported maps (DP `symbols` first, then Logic, Cubase, Studio Pro), with a per-DAW translation table from MusicXML names (layer 2) | `NtdEngine` |
| Later, optional | NTD Engine: use a map entry's symbol as extra evidence in `matchArticulationName` (Dorico `techniqueIDs`, DP `symbols`, Studio Pro and Logic symbols) | `NtdEngine` |
| Later, optional | Show marks in UIs (NTD profile cards, website terminology pages), with a SMuFL font (layer 3) | `NtdEngine`, `OwnLifeAudioWebsite` |

Only N1 is proposed now. Each later item needs its own decision and spec.

## 11. Open decisions

1. **Vocabulary.** MusicXML element names (recommended: standard, documented, and they map directly to MusicXML export) or SMuFL glyph names (finer, but a drawing vocabulary, not a semantic one). Decide before N1, because changing it means rewriting every value.
2. **Spanners.** Leave legato, glissando and hairpins without notation (recommended for N1), or add a `spanner` property (`slur`, `glissando`, `crescendo`, `diminuendo`) later.
3. **Text language and spelling.** Conventional Italian/French abbreviations as engravers write them (recommended), in one spelling each. Localised or alternative spellings would go in a later `textAliases`, not now.
4. **`revertText`.** Include it in N1 (recommended: cheap, and every DAW map with a "pizz." entry needs an "arco" entry to switch back), or leave state handling entirely to consumers.
5. **Instrument-family dependence.** One notation per articulation (recommended). A few marks differ by family (`muted` is `stopped` on horn, text elsewhere); handle those by leaving them empty rather than adding family rules.
