# Knowledge-base adapter contract

`adapter:` selects the layout: `generic` for the self-contained layout below, `investrag` for an existing INVESTRAG knowledge base. Both adapters share one entry: the CLI loads the configuration, the adapter resolves paths and records, and `validate`, `build`, and `coverage` consume the same result.

`adapter: generic` reads a standalone knowledge base rooted at the directory passed to the CLI. The root contains `ontology.yaml`; `schema_version: 1`, `id`, `root`, `title`, `subtitle`, `segments`, `facets`, and `nodes` define the graph. See the synthetic fixture in `tests/fixtures/knowledge-base` for an executable example with a layout independent of the demos. No repository-specific directories or scripts are required.

The required `paths` mapping selects locations relative to that root:

| Field | Meaning | Required at validation |
| --- | --- | --- |
| `sources` | Directory for source records; contents are not parsed. | Existing directory |
| `extracted` | Directory for extracted records; contents are not parsed. | Existing directory |
| `companies` | Directory containing company Markdown cards with YAML frontmatter; only immediate `*.md` files are read. | Existing directory (may be empty) |
| `concept` | Human-readable ontology documentation; nodes are defined in `ontology.yaml`, not parsed from this file. | Existing file |
| `edges` | JSON file containing an `edges` array with `from`, `to`, `relation`, `confidence`, and `facets`; optional `evidence` list of source paths. | Existing file |
| `output` | Default output directory; `build` writes `index.html` there. | Created by build if absent |

All configured paths must be nonempty relative paths without `..` or backslashes; symlinks must resolve inside the ontology root. `build --out` may choose another output file, but it must stay inside the ontology root. Company, node, and edge `evidence` entries are nonempty lists of existing files relative to the root, subject to the same containment restrictions; they need not be under `extracted`. Nodes and edges may omit `evidence`, but `coverage` then reports them under `missingEvidence`. The output links are relative to the output file, so evidence must accompany a moved graph for links to work.

A company card declares `company_id`, `name`, `ticker`, and `exposures`. Each exposure declares a unique `business_id` within its company, `node`, `role` (`direct` or `adjacent`), `facets`, `commercial` (null, `研发`, `验证`, `试产`, or `在售`), `revenue_disclosed`, a quoted ISO `as_of` date, `verification_status` (`unverified`, `verified`, `disputed`, `outdated`), and `evidence`. Node and facet references must exist in the configuration. Optional legacy `chain_nodes` and `chain_adjacent` must agree with exposures.

The Python interface is `GenericAdapter(directory, paths, errors)`: `paths` holds the safely resolved configured locations; `edges(errors)` returns edge records; `companies(nodes, facets, errors)` returns company records. Errors accumulate as readable messages in the supplied list. Configuration validation, graph rendering, and coverage use those records. This is a local filesystem adapter, with no network or automatic source extraction.

## INVESTRAG adapter

`adapter: investrag` reads an existing INVESTRAG knowledge base rooted at the directory passed to the CLI. It is a layout reader only: the legacy graph generator, its entry point, and its outputs live in the external knowledge base, not in this repository. `paths` takes the generic keys plus two required directories:

| Field | INVESTRAG location |
| --- | --- |
| `sources` | `01_sources/raw` |
| `source_index` | `01_sources/source_index` |
| `extracted` | `01_sources/extracted` |
| `companies` | `02_knowledge/companies` |
| `concepts` | `02_knowledge/concepts` |
| `concept` | one concept or ontology Markdown page; may contain embedded edges |
| `edges` | generated edges JSON; optional when `edge_kind` selects an embedded block |
| `output` | build output directory |

For concept cards containing fenced JSON, set a nonempty top-level `edge_kind` to the block's `_kind`; the adapter reads the first matching block from `paths.concept` instead of `paths.edges`. `allow_missing_edges: true` accepts a missing block. Edges default to `feeds` and `low` when relation and confidence are absent. Any configured path is still checked for safety. Edges retain their extra fields (including `grades` and source references), and host-absolute paths are rejected. Source references on edges are retained as data, but are not checked for existence or made into links. When `nodes` is omitted, the adapter reads node tables from the concept card with an `ID` or `节点` first column; if neither yields nodes, validation identifies `paths.concept`. It retains historical marks in `grades` and maps marks matching declared facets into `facets`; unrecognized marks remain in `grades`. Declare `nodes` explicitly to keep the existing configuration-driven behavior. Use `build <directory> --adapter investrag` to assert that the configuration selects this adapter; it does not override the configuration.

The legacy `investrag/build_ontology_view.py` remains available. The generic viewer does not yet reproduce all legacy semantics or features, and no production graph parity has been verified. Do not replace the legacy builder based on the synthetic fixture alone.

Company cards may sit directly in the companies directory or one level deep (`02_knowledge/companies/<code>_<name>/<code>_<name>.md`). Field mapping: `code` fills `ticker` when `ticker` is absent; `company_id` defaults to the card filename stem; `chain_exposures` is accepted as the business-level list and must equal `exposures` when both are present. `chain_nodes` means direct and `chain_adjacent` means adjacent; when both legacy fields and `exposures` exist, they must name the same nodes per role, otherwise validation fails and names the card and node. `chain_grade` is optional; each key must be a known node already declared by that card, and each value a nonempty grade list.

Legacy-only cards (no `exposures`/`chain_exposures`) stay read-only: their `chain_nodes`/`chain_adjacent` become direct/adjacent records with no evidence, and `coverage` lists their `company_id` under `unmigratedCards`. Cards without mappings for the selected root are not included. Cards with no mappings to any industry appear as `unmappedCards` in coverage and trigger a graph warning: their industry is unknown, so they require review. Other-industry mappings in a selected card are excluded from this graph and their business details are validated when that industry is selected; unknown nodes in the selected root still fail validation. Ordinary Markdown notes without frontmatter are ignored; files named like company cards or containing company-card fields must have valid frontmatter.

Coverage manifest categories: `unmappedNodes`, `unresolved`, `staleAssignments`, `missingAssignments`, `invalidEvidence`, `unmigratedCards`, `unquantifiedExposures`, `missingEvidence` (node/edge source gaps with counts), `missingTippingPoints`, and `errors`; INVESTRAG also reports `unmappedCards`. `unquantifiedExposures` lists direct business records with no `revenue_exposure_pct`: a gap to research, not a failure and not a zero share.

A synthetic INVESTRAG-layout fixture lives in `tests/fixtures/investrag-kb`; it contains no real company, research, position, or personal data.

From the skill directory, try a fixture (copy it first to keep generated output out of the source tree):

```sh
cp -R tests/fixtures/knowledge-base "$TMPDIR/ontology-kb"
uv run --with pyyaml python -m ontology.cli validate "$TMPDIR/ontology-kb"
uv run --with pyyaml python -m ontology.cli coverage "$TMPDIR/ontology-kb" --json
uv run --with pyyaml python -m ontology.cli build "$TMPDIR/ontology-kb"
```

If a path error occurs, create the named file/directory or correct its `paths` entry. If an evidence error names a card and path, restore the evidence file or update the exposure; paths outside the root are rejected, including escaping symlinks. Validation errors prevent a build from writing output.

The ten legacy registry configurations are in `investrag/registry/<name>/ontology.yaml`. Specify the knowledge-base root and an external config explicitly, for example: `python -m ontology.cli validate /path/to/kb --config investrag/registry/pcb/ontology.yaml`. The `--config` option also works with `coverage` and `build`; input and output paths remain relative to the knowledge-base root. Production parity remains incomplete; retain the old builder.
