
import os
import getpass
import zipfile
import requests
from pathlib import Path
from roboflow import Roboflow


# ==========================================
# AEGIS - PEOPLE DETECTION DATASET COLLECTION
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATA_ROOT = PROJECT_ROOT / "data" / "raw" / "people"

DATASETS = {
    "dataset_1": DATA_ROOT / "dataset_1",
    "dataset_2": DATA_ROOT / "dataset_2",
    "dataset_3": DATA_ROOT / "dataset_3",
    "dataset_4": DATA_ROOT / "dataset_4",
    "dataset_5": DATA_ROOT / "dataset_5",
}

for folder in DATASETS.values():
    folder.mkdir(parents=True, exist_ok=True)


# ==========================================
# HELPER FUNCTIONS
# ==========================================

def count_files(folder):
    return sum(
        1 for file in folder.rglob("*")
        if file.is_file()
    )


def download_roboflow(workspace, project_name, version_number, destination):

    print(f"\nDownloading Roboflow: {project_name}")

    if count_files(destination) > 0:
        print("Destination already contains files. Skipping.")
        return

    api_key = getpass.getpass("Enter your Roboflow API Key: ")

    rf = Roboflow(api_key=api_key)

    project = rf.workspace(workspace).project(project_name)
    version = project.version(version_number)

    dataset = version.download(
        "yolov8",
        location=str(destination),
        overwrite=True
    )

    print("Downloaded successfully:", dataset.location)




def download_mot(url, destination, dataset_name):

    print(f"\nProcessing {dataset_name}...")

    zip_path = destination / f"{dataset_name}.zip"

    # Check whether dataset is already extracted
    extracted_dirs = [
        folder for folder in destination.iterdir()
        if folder.is_dir()
    ]

    extracted_files = [
        file for file in destination.iterdir()
        if file.is_file() and file.suffix.lower() != ".zip"
    ]

    if extracted_dirs or extracted_files:
        print("Dataset appears to be already extracted. Skipping.")
        return

    # Check whether ZIP already exists
    if zip_path.exists():
        print("ZIP file already exists. Skipping download.")

    else:
        print(f"Downloading {dataset_name}...")

        response = requests.get(
            url,
            stream=True,
            timeout=(30, 120)
        )
        response.raise_for_status()

        total_size = int(response.headers.get("content-length", 0))
        downloaded = 0

        with open(zip_path, "wb") as file:

            for chunk in response.iter_content(
                chunk_size=1024 * 1024
            ):

                if chunk:
                    file.write(chunk)
                    downloaded += len(chunk)

                    if total_size:
                        progress = downloaded / total_size * 100

                        print(
                            f"\rDownload progress: {progress:.1f}%",
                            end=""
                        )

        print("\nDownload completed.")

    # Extract ZIP
    print(f"Extracting {dataset_name}...")

    try:
        with zipfile.ZipFile(zip_path, "r") as archive:
            bad_file = archive.testzip()

            if bad_file:
                raise zipfile.BadZipFile(
                    f"Corrupted file: {bad_file}"
                )

            archive.extractall(destination)

        print("Extraction completed successfully.")

        # Remove ZIP only after successful extraction
        zip_path.unlink()

        print(f"{dataset_name} is ready!")

    except Exception as error:
        print(f"Extraction failed: {error}")
        print("ZIP file preserved for recovery.")
        raise
















# ==========================================
# MAIN DOWNLOAD PROCESS
# ==========================================

def main():

    print("=" * 60)
    print("AEGIS - PEOPLE DETECTION DATASET DOWNLOAD")
    print("=" * 60)

    # Dataset 1 - Crowd Counting
    print("\n[1/5] CROWD COUNTING DATASET")

    download_roboflow(
        workspace="crowd-dataset",
        project_name="crowd-counting-dataset-w3o7w",
        version_number=2,
        destination=DATASETS["dataset_1"]
    )

    # Dataset 2 - Crowd Detection
    print("\n[2/5] CROWD DETECTION DATASET")

    download_roboflow(
        workspace="pac-hack",
        project_name="crowd-detection-n30gw",
        version_number=3,
        destination=DATASETS["dataset_2"]
    )

    # Dataset 3 - MOT20
    print("\n[3/5] MOT20")

    download_mot(
        url="https://motchallenge.net/data/MOT20.zip",
        destination=DATASETS["dataset_3"],
        dataset_name="MOT20"
    )

    # Dataset 4 - MOT17
    print("\n[4/5] MOT17")

    download_mot(
        url="https://motchallenge.net/data/MOT17.zip",
        destination=DATASETS["dataset_4"],
        dataset_name="MOT17"
    )

    # Dataset 5 - Person Detection
    print("\n[5/5] PERSON DETECTION")

    download_roboflow(
        workspace="me-kqege",
        project_name="person-va3hs",
        version_number=1,
        destination=DATASETS["dataset_5"]
    )

    # ======================================
    # FINAL SUMMARY
    # ======================================

    print("\n" + "=" * 60)
    print("PEOPLE DATASET DOWNLOAD SUMMARY")
    print("=" * 60)

    for name, folder in DATASETS.items():

        print(f"\n{name}")
        print("Files:", count_files(folder))
        print("Location:", folder)

    print("\nALL DOWNLOAD OPERATIONS FINISHED!")


if __name__ == "__main__":
    main()
