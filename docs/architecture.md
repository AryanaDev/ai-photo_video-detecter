# Architecture Notes

## System Shape

- Mobile app authenticates with Supabase Auth
- Mobile uploads media to Supabase Storage under `media-uploads/<user-id>/...`
- Mobile asks the API to create and start an analysis session
- FastAPI orchestrates the pipeline layer-by-layer
- Each layer writes partial state to Supabase-backed tables through the repository abstraction
- Mobile polls detail/status endpoints and renders timeline + partial results

## Backend Structure

- `app/api`: HTTP surface and dependency container
- `app/repositories`: persistence abstraction with in-memory and Supabase implementations
- `app/services/media`: file validation, hashing, probing, ffmpeg lookup
- `app/services/pipeline`: orchestration and layer functions
- `app/services/scoring`: transparent final trust engine

## Scoring Model

- Each analytical layer returns a `score_signal` in `[0, 1]`
- Layer confidence pulls low-confidence outputs back toward neutral instead of over-penalizing
- Contradictions subtract deterministic penalties by severity
- Final verdict selection is rule-based and transparent

## Extension Points

- `app/services/pipeline/layers/visual.py`: replace heuristics with a true artifact model
- `app/services/pipeline/layers/physics.py`: add stronger screen-recapture and rolling-shutter models
- `app/services/provenance/c2pa.py`: swap CLI probing for a richer library integration
- `app/services/audio/analysis.py`: plug in voice spoofing or lip-sync models
- `packages/scoring/src/weights.json`: central place for tuning weights and penalties
