import getpass
from pathlib import Path

from roboflow import Roboflow
import kagglehub


# ==========================================
# AEGIS - FIRE & SMOKE DATASET COLLECTION
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATA_ROOT = PROJECT_ROOT / "data" / "raw" / "fire_smoke"

DATASETS = {
    "dataset_1": DATA_ROOT / "dataset_1",
    "dataset_2": DATA_ROOT / "dataset_2",
    "dataset_3": DATA_ROOT / "dataset_3",
}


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


def download_kaggle(dataset_handle, destination):

    destination.mkdir(parents=True, exist_ok=True)

    if count_files(destination) > 0:
        print(f"Already contains files: {destination}")
        return

    print(f"\nDownloading Kaggle dataset: {dataset_handle}")

    kagglehub.dataset_download(
        dataset_handle,
        output_dir=str(destination)
    )

    print("Saved to:", destination)


def main():

    print("=" * 60)
    print("AEGIS - FIRE & SMOKE DATASET DOWNLOAD")
    print("=" * 60)

    DATA_ROOT.mkdir(parents=True, exist_ok=True)

    # Dataset 1: Roboflow - Fire & Smoke
    print("\n[1/3] FIRE & SMOKE - ROBOFLOW")

    download_roboflow(
        workspace="project-fuk7u",
        project_name="fire-and-smoke-detection-jxdpt",
        version_number=4,
        destination=DATASETS["dataset_1"]
    )

    # Dataset 2: RGBT-3M
    print("\n[2/3] RGBT-3M - KAGGLE")

    download_kaggle(
        dataset_handle="seddiktrk/rgbt-3m",
        destination=DATASETS["dataset_2"]
    )

    # Dataset 3: Smoke & Fire Detection
    print("\n[3/3] SMOKE FIRE DETECTION - KAGGLE")

    download_kaggle(
        dataset_handle="sayedgamal99/smoke-fire-detection-yolo",
        destination=DATASETS["dataset_3"]
    )

    print("\n" + "=" * 60)
    print("DOWNLOAD SUMMARY")
    print("=" * 60)

    for name, path in DATASETS.items():
        print(f"{name}: {count_files(path)} files")
        print(f"Location: {path}")

    print("\nFIRE & SMOKE COLLECTION FINISHED!")


if __name__ == "__main__":
    main()