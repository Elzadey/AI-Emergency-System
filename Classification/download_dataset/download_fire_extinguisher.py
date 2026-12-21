import getpass
from pathlib import Path

from roboflow import Roboflow


# ==========================================
# AEGIS - FIRE EXTINGUISHER DATASET COLLECTION
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATA_ROOT = PROJECT_ROOT / "data" / "raw" / "Fire_Extinguisher"

DATASET_1 = DATA_ROOT / "dataset_1"
DATASET_2 = DATA_ROOT / "dataset_2"


def count_files(folder):
    return sum(1 for file in folder.rglob("*") if file.is_file())


def download_roboflow(workspace, project_name, version_number, destination):

    destination.mkdir(parents=True, exist_ok=True)

    image_extensions = {".jpg", ".jpeg", ".png", ".bmp"}

    has_images = any(
        p.suffix.lower() in image_extensions
        for p in destination.rglob("*")
        if p.is_file()
    )

    if (destination / "data.yaml").exists() and has_images:
        print(f"Already downloaded: {destination}")
        return

    print(f"\nDownloading: {project_name}")

    api_key = getpass.getpass("Enter your Roboflow API Key: ")

    rf = Roboflow(api_key=api_key)
    project = rf.workspace(workspace).project(project_name)
    version = project.version(version_number)

    dataset = version.download(
        "yolov8",
        location=str(destination),
        overwrite=True
    )

    print("Saved to:", dataset.location)


def main():

    print("=" * 60)
    print("AEGIS - FIRE EXTINGUISHER DATASET DOWNLOAD")
    print("=" * 60)

    DATA_ROOT.mkdir(parents=True, exist_ok=True)

    # ======================================
    # DATASET 1 - ALREADY DOWNLOADED
    # ======================================

    # Dataset 1: Roboflow
    # workspace = "raghav-3agle"
    # project_name = "fire-extinguisher-qi2vt"
    # version_number = 1
    #
    # This dataset is already downloaded.
    # Do NOT download it again.

    # ======================================
    # DATASET 2 - NEW ROBOFLOW DATASET
    # ======================================

    print("\n[2/2] FIRE EXTINGUISHER - ROBOFLOW")

    download_roboflow(
        workspace="fire-extinguisher",
        project_name="fireextinguisher-z5atr",
        version_number=2,
        destination=DATASET_2
    )

    # ======================================
    # FINAL SUMMARY
    # ======================================

    print("\n" + "=" * 60)
    print("DOWNLOAD SUMMARY")
    print("=" * 60)

    print(f"Dataset 1: {count_files(DATASET_1)} files")
    print(f"Location: {DATASET_1}")

    print(f"Dataset 2: {count_files(DATASET_2)} files")
    print(f"Location: {DATASET_2}")

    print("\nFIRE EXTINGUISHER COLLECTION FINISHED!")


if __name__ == "__main__":
    main()