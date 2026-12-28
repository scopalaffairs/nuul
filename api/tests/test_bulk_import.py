import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from routes.bulk_import import BulkImportManager


@pytest.mark.asyncio
async def test_process_file_content_from_path_reads_and_delegates(tmp_path):
    note_file = tmp_path / "note.md"
    note_file.write_text("# Title\n\nBody text.")

    manager = BulkImportManager()
    job = MagicMock()
    db = MagicMock()

    with patch.object(manager, "_process_file_content", new_callable=AsyncMock) as mock_process:
        mock_process.return_value = []
        await manager._process_file_content_from_path(str(note_file), "note.md", job, db)

    mock_process.assert_called_once()
    call_args = mock_process.call_args
    assert call_args.args[0] == "note.md"
    assert b"Body text." in call_args.args[1]
    assert call_args.args[2] is job
    assert call_args.args[3] is db
