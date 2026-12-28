from scripts.import_chatgpt_folder import build_asset_map

HEX_A = "file_000000000a1b2c3d4e5f60718293a4b5"
HEX_B = "file_000000001b2c3d4e5f60718293a4b5c6"


def test_asset_map_matches_every_export_filename_shape(tmp_path):
    for name in (
        f"{HEX_A}-IMG_0001.jpeg",
        f"0a1b2c3d4e5f607#{HEX_B}#p_2.jpg-p_2.jpg",
        "file-AbCdEfGhIjKlMnOpQrStUvWx-photo.png",
        "notes-about-file_handling.txt",
    ):
        (tmp_path / name).write_bytes(b"x")

    asset_map = build_asset_map(tmp_path)

    assert asset_map[f"sediment://{HEX_A}"].name == f"{HEX_A}-IMG_0001.jpeg"
    assert asset_map[f"sediment://{HEX_B}"].name.endswith("p_2.jpg")
    assert asset_map["file-service://file-AbCdEfGhIjKlMnOpQrStUvWx"].name.endswith("photo.png")
    assert len(asset_map) == 3
