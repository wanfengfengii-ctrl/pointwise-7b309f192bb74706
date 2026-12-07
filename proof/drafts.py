import json
from dataclasses import dataclass

from art.catalog import get_wall
from edition.history import resolve_proof_base
from edition.store import edition_transaction
from proof.preview import ProofPreview, preview_correction
from proof.validation import CellEdit, validate_edits
from wire import Problem, identifier, json_text


@dataclass(frozen=True)
class ProofDraft:
    proof_id: int
    wall_id: str
    base_id: str
    edits: tuple[CellEdit, ...]
    preview: ProofPreview

    def to_payload(self):
        return {
            'proof_id': self.proof_id,
            'wall_id': self.wall_id,
            'base_id': self.base_id,
            'edits': [edit.to_payload() for edit in self.edits],
            'preview': self.preview.to_payload(),
        }


def get_draft(db, proof_id):
    row = db.execute('SELECT * FROM proofs WHERE proof_id = ?', (proof_id,)).fetchone()
    if row is None:
        raise Problem(404, 'PROOF_NOT_FOUND', 'proof is not saved')
    edits = tuple(CellEdit(**item) for item in json.loads(row['edits']))
    preview = ProofPreview.from_payload(json.loads(row['preview']))
    return ProofDraft(row['proof_id'], row['wall_id'], row['base_id'], edits, preview)


def submit_draft(path, wall_id, base_id, raw_edits):
    wall_id = identifier(wall_id, 'wall_id')
    base_id = identifier(base_id, 'base_id')
    with edition_transaction(path) as db:
        wall = get_wall(db, wall_id)
        base_grid = resolve_proof_base(db, wall, base_id)
        edits = validate_edits(wall.geometry, raw_edits)
        edit_data = json_text([edit.to_payload() for edit in edits])
        original = db.execute(
            'SELECT proof_id FROM proofs WHERE wall_id = ? AND base_id = ? AND edits = ?',
            (wall_id, base_id, edit_data),
        ).fetchone()
        if original is not None:
            return get_draft(db, original['proof_id'])
        preview = preview_correction(base_grid, wall.geometry, edits)
        created = db.execute(
            'INSERT INTO proofs(wall_id, base_id, edits, preview) VALUES (?, ?, ?, ?)',
            (wall_id, base_id, edit_data, json_text(preview.to_payload())),
        )
        return ProofDraft(created.lastrowid, wall_id, base_id, edits, preview)
