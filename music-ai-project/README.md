# Music AI Project (Hybrid MuseScore + Transformer Pipeline)

A research-grade, local-first hybrid Music AI scaffold that combines:

- **MuseScore 4 plugin UI** (QML + JS) for metadata tagging, nested spans, and model control.
- **Python ML pipeline** for tokenization, training, and deterministic post-processing.
- **Structured JSON tagging schema** with strict nesting and UUID validation.
- **Hybrid Algorithmic + ML generation layer** for deterministic constraints and transformations.

This repository is designed for **modularity, expandability, and backward-compatible evolution**.

---

## 1) Project Structure

```text
music-ai-project/
  README.md
  plugin/
    plugin.qml
    metadata_manager.js
    span_editor.js
    model_panel.js
    utils.js
  ml/
    train.py
    model.py
    tokenizer.py
    reconstructor.py
    pipeline_runner.py
    dataset.py
    preprocess.py
    hybrid_engine.py
    config.yaml
    requirements.txt
  config/
    tag_registry.json
  dataset/
    sample_piece/
      sample_piece.musicxml
      sample_piece.tags.json
  tools/
    audiveris_integration.py
```

---

## 2) Architecture Overview

### System Layers

1. **Authoring & Tagging Layer (MuseScore plugin)**
   - Edit global tags.
   - Add/edit/delete nested spans.
   - Validate metadata before training.
   - Trigger tokenizer/training/transform command generation.

2. **Data & Tokenization Layer (Python)**
   - Parse MusicXML event streams.
   - Validate nested span metadata.
   - Merge metadata + symbolic music into token sequences.
   - Build expandable vocabulary from dataset + registry.

3. **Modeling Layer (Transformer)**
   - Decoder-only GPT-style model with RoPE, RMSNorm, GELU.
   - Voice/measure/span-depth auxiliary embeddings.
   - Optional span-boundary auxiliary head.

4. **Hybrid Deterministic Layer**
   - Enforce constraints (voice ranges).
   - Rule-based harmonic/contrapuntal hooks.
   - Deterministic transformations (major→minor, inversion, fugueify hooks).

5. **I/O + OMR Integration**
   - Audiveris integration utility for OMR-to-MusicXML workflow.

### Data Flow Diagram

```mermaid
flowchart LR
    A[Score Image/PDF] -->|OMR| B[Audiveris]
    B --> C[MusicXML]
    D[tags.json] --> E[Tokenizer]
    C --> E
    F[tag_registry.json] --> E
    E --> G[tokens.txt + vocab.json]
    G --> H[Transformer Training]
    H --> I[Checkpoint]
    I --> J[Token Generation]
    J --> K[Hybrid Constraint Engine]
    K --> L[Transformed Tokens]
    L --> M[MusicXML Export / MuseScore Regeneration]
```

---

## 3) Tagging Schema (Strict)

The plugin and preprocessing utilities enforce this schema shape:

```json
{
  "schema_version": "1.0",
  "piece_id": "string",
  "global": {
    "COMPOSER": "string",
    "GENRE": "string",
    "FORM": "string",
    "ERA": "string",
    "KEY": "string",
    "TIME_SIGNATURE": "string",
    "INSTRUMENTATION": ["string"]
  },
  "spans": [
    {
      "id": "uuid-string",
      "category": "TECHNIQUE | SECTION | HARMONY | MOTIF | RHYTHM",
      "name": "string",
      "start": { "measure": "integer", "beat": "float", "voice": "optional integer" },
      "end": { "measure": "integer", "beat": "float", "voice": "optional integer" },
      "children": []
    }
  ]
}
```

### Validation Rules

- `schema_version` must be `1.0`.
- every span must have a **unique UUID**.
- child spans must be fully contained in parent span range.
- start position must not exceed end position.
- categories are registry-backed and extensible.

---

## 4) Tokenization Grammar

### Global Tokens (sequence prefix)

- `<COMPOSER:BACH>`
- `<GENRE:BAROQUE>`
- `<FORM:FUGUE>`
- `<ERA:BAROQUE>`
- `<KEY:C_MAJOR>`
- `<TIME:4_4>`
- `<INSTRUMENTATION:PIANO,VIOLIN>`
- `<START_PIECE>`

### Span Tokens (inline, stack-safe nesting)

- `<TECHNIQUE:FUGUE_START>` ... `<TECHNIQUE:FUGUE_END>`
- `<SECTION:EXPOSITION_START>` ... `<SECTION:EXPOSITION_END>`
- `<HARMONY:MODULATION_START>` ... `<HARMONY:MODULATION_END>`
- `<MOTIF:SUBJECT_ENTRY_START>` ... `<MOTIF:SUBJECT_ENTRY_END>`

### Note/Event Tokens

- `<MEASURE:12>`
- `<VOICE:1>`
- `<PITCH:60>` or `<REST>`
- optional tie tokens: `<TIE:START>`, `<TIE:STOP>`, `<TIE:CONTINUE>`
- optional slur tokens: `<SLUR:1:START>`, `<SLUR:1:STOP>`
- optional articulation tokens: `<ARTIC:STACCATO>`, `<ARTIC:TENUTO>`, `<ARTIC:ACCENT>`
- `<DUR:QUARTER>`
- optional context tokens (`<TIME:4_4>`, `<KEYSIG:0_MAJOR>`)
- `<END_PIECE>`

### Transform Tokens (generation-time)

- `<TRANSFORM:MAJOR_TO_MINOR>`
- `<TRANSFORM:STYLE_TRANSFER:BACH>`
- `<TRANSFORM:GENREIFY:BAROQUE>`

---

## 5) MuseScore Plugin Description

File: `plugin/plugin.qml`

### Panels

1. **Metadata Panel**
   - Editable global fields.
   - JSON preview.
   - local validation against required schema fields.

2. **Span Tagging Panel**
   - Add / edit / delete span entries.
   - Parent span targeting for nesting.
   - visual list with depth indentation.

3. **Model Panel**
   - Dataset path and project path controls.
   - tokenizer rebuild command generation.
   - train / fine-tune command generation.
   - transform command generation.
  - tokens → MusicXML reconstruction command generation.
  - one-shot transform + reconstruct command chaining.
  - one-click local execution: transform → reconstruct → integrity check → open MusicXML.
  - recent output history with one-click reopen for prior regenerated scores.
  - local persisted history (survives plugin restarts) with clear action.

### Plugin JS Modules

- `metadata_manager.js`: schema checks, UUID generation, metadata normalization.
- `span_editor.js`: nested span CRUD + containment checks.
- `model_panel.js`: local command builders for tokenizer/train/transform.
- `utils.js`: color/depth formatting helpers and list parsing.

> Note: This scaffold is local-first and intentionally avoids cloud dependencies.

---

## 6) Transformer Layout

Implemented in `ml/model.py`.

### Core Design

- Decoder-only transformer (GPT-style)
- Token embedding: **512**
- RoPE positional encoding
- Voice embedding: configurable (default 24)
- Measure embedding: configurable (default 32)
- Span depth embedding: configurable (default 16)
- 16 layers
- 8 heads
- Feedforward dim: 2048
- GELU activation
- RMSNorm
- Dropout: 0.1
- Context length: configurable (default 4096)

### Losses

- next-token cross entropy
- optional span-boundary auxiliary loss head

---

## 7) Hybrid Algorithmic + ML Layer

Implemented in `ml/hybrid_engine.py`.

### Current deterministic features

- voice range clamping per voice map.
- region-aware deterministic transform application hooks.
- major→minor conversion and inversion postprocess hooks.
- contrapuntal constraint pass placeholder (`avoid_parallel_fifths_stub`) for extension.

This module is intended to run **during or immediately after token generation** as a rule-based filter.

---

## 8) Training Curriculum

Configured conceptually in `ml/config.yaml`:

1. **Phase 1 — Core syntax**
   - notes, durations, voices, measure progression
2. **Phase 2 — Global conditioning**
   - composer/genre/form/era/key/time instrumentation
3. **Phase 3 — Span conditioning**
   - technique/section/harmony/motif/rhythm boundaries
4. **Phase 4 — Hybrid fine-tune**
   - transformations, regional regeneration, constrained decoding

Optional extension: multi-task heads for span/form prediction.

---

## 9) Setup and Usage

## Python setup

```bash
cd ml
pip install -r requirements.txt
```

## Build tokenizer vocabulary

```bash
python tokenizer.py build-vocab \
  --dataset-dir ../dataset \
  --registry ../config/tag_registry.json \
  --output ./vocab.json
```

## Encode dataset to token files

```bash
python tokenizer.py encode-dataset \
  --dataset-dir ../dataset \
  --registry ../config/tag_registry.json
```

## Validate metadata JSON

```bash
python preprocess.py validate --tags-json ../dataset/sample_piece/sample_piece.tags.json
```

## Train model

```bash
python train.py --dataset-dir ../dataset --config ./config.yaml
```

## Apply deterministic transform

```bash
python preprocess.py transform \
  --input ../dataset/sample_piece/sample_piece.tokens.txt \
  --transform MAJOR_TO_MINOR \
  --output ../dataset/sample_piece/sample_piece.transformed.tokens.txt
```

## Reconstruct tokens back to MusicXML (+ tags JSON)

```bash
python reconstructor.py \
  --input ../dataset/sample_piece/sample_piece.transformed.tokens.txt \
  --output-musicxml ../dataset/sample_piece/sample_piece.reconstructed.musicxml \
  --output-tags-json ../dataset/sample_piece/sample_piece.reconstructed.tags.json \
  --piece-id sample_piece_reconstructed
```

The reconstructor preserves and rebuilds:

- voice assignments,
- measures and note durations,
- ties/slurs/articulations (when present in tokens),
- nested span metadata from `<CATEGORY:NAME_START/END>` tokens,
- global metadata tags (composer, genre, form, era, key, time signature, instrumentation).

## One-click plugin pipeline execution

The Model panel includes a **Run + Open in MuseScore** action that executes:

1. deterministic/AI transform on source tokens,
2. token-to-MusicXML reconstruction,
3. metadata schema validation,
4. round-trip integrity check via tokenizer,
5. automatic open of reconstructed MusicXML in MuseScore.

Internally this uses `ml/pipeline_runner.py` and reports errors in the plugin execution log.

---

## 10) Audiveris OMR Integration

Use `tools/audiveris_integration.py`:

```bash
python tools/audiveris_integration.py \
  --audiveris "C:/path/to/audiveris.bat" \
  --input-image "C:/scores/page1.png" \
  --output-dir "./dataset/omr_output"
```

Then pair exported MusicXML with a `.tags.json` file and process through tokenizer.

---

## 11) Expandability and Backward Compatibility

### Add new composers/genres/techniques

1. Edit `config/tag_registry.json`.
2. Append values under `global_categories` or `span_categories`.
3. Re-run vocabulary build.

### Regenerate tokenizer artifacts

- Re-run `tokenizer.py build-vocab`.
- Re-run `tokenizer.py encode-dataset`.
- Existing raw MusicXML + `.tags.json` remain valid due to schema-versioned metadata.

### Compatibility strategy

- Schema pinned by `schema_version`.
- Registry expansion is additive.
- Tokenizer can be retrained without rewriting raw source data.

---

## 12) Multi-Page / Conductor-Style Considerations

This scaffold supports larger scores through:

- measure-based span addressing.
- voice-aware token channels.
- context length scaling in config.
- modular plugin architecture for future controls:
  - voice separation workflows,
  - instrument swapping maps,
  - selective part visibility/hiding.

These advanced score operations can be connected to MuseScore APIs in iterative plugin releases.

---

## 13) End-to-End Example Workflow

1. Import or create score in MuseScore.
2. Tag metadata + nested spans in plugin UI.
3. Save MusicXML + `.tags.json` pair into dataset folder.
4. Build vocab and encode dataset into token sequences.
5. Train / fine-tune transformer.
6. Generate tokens and apply hybrid deterministic constraints.
7. Convert generated sequence to MusicXML (extension point) and open in MuseScore.

---

## 14) Roadmap

### v0.1 (current scaffold)

- Plugin UI + metadata/span operations
- Tokenizer and training skeleton
- Deterministic hybrid engine hooks
- OMR integration helper

### v0.2

- Full MuseScore file I/O persistence integration
- plugin-to-training subprocess execution hooks
- generation-to-MusicXML reconstructor

### v0.3

- contrapuntal validator (parallel fifth/octave detection)
- advanced region editing and partial regeneration tools
- richer attention routing (explicit local/global head masking)

---

## 15) Design Decisions (Why this architecture)

- **Local-first**: privacy-friendly and deterministic tooling for researchers.
- **Separation of concerns**: plugin handles labeling UX; Python handles ML compute.
- **Schema-driven metadata**: robust long-term dataset maintenance.
- **Registry-driven vocab**: extensibility without raw data migration.
- **Hybrid generation**: combines expressive ML with strict musical constraints.
