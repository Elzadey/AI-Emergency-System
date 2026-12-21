from pathlib import Path
import requests
import zipfile
import shutil

# ==========================================
# AEGIS - EMERGENCY SCENARIOS DATA DOWNLOADER
# ==========================================

PROJECT_ROOT = Path(r"D:\AEGIS")

DATASET_ROOT = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "emergency_scenarios"
)

DATASETS = {
    "dataset_1": {
        "name": "Evacuation Data and Pathfinder Outputs",
        "url": (
            "https://zenodo.org/records/21631296/files/"
            "Evacuation_Data_and_Pathfinder_Outputs.zip?download=1"
        ),
    },

    "dataset_2": {
        "name": "Mendeley Emergency Scenarios",
        "url": "https://data.mendeley.com/public-api/zip/c8zgxzmvy6/download/1",
    },
}


def download_and_extract(dataset_id, info):

    destination = DATASET_ROOT / dataset_id
    zip_path = destination / "dataset_download.zip"

    destination.mkdir(parents=True, exist_ok=True)

    print("\n" + "=" * 65)
    print(f"DATASET: {info['name']}")
    print("=" * 65)

    # Avoid downloading again if files already exist
    existing_files = [
        f for f in destination.rglob("*")
        if f.is_file() and f.name != zip_path.name
    ]

    if existing_files:
        print(f"Already extracted: {len(existing_files)} files")
        print(f"Location: {destination}")
        return True

    try:
        print("Starting download...")

        with requests.get(
            info["url"],
            stream=True,
            timeout=(30, 180)
        ) as response:

            response.raise_for_status()

            total_size = int(
                response.headers.get("content-length", 0)
            )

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

        print("\nDownload completed!")

        # Verify ZIP integrity
        if not zipfile.is_zipfile(zip_path):
            raise ValueError("Downloaded file is not a valid ZIP archive.")

        print("Checking ZIP integrity...")

        with zipfile.ZipFile(zip_path, "r") as archive:

            bad_file = archive.testzip()

            if bad_file:
                raise ValueError(
                    f"Corrupted ZIP member: {bad_file}"
                )

            print("ZIP integrity: PASSED")

            # Extract files
            print("Extracting dataset...")

            archive.extractall(destination)

        # Remove downloaded ZIP after successful extraction
        zip_path.unlink()

        extracted_files = [
            f for f in destination.rglob("*")
            if f.is_file()
        ]

        print("\nEXTRACTION SUCCESSFUL")
        print(f"Total extracted files: {len(extracted_files)}")
        print(f"Saved at: {destination}")

        return True

    except Exception as error:

        print(f"\nDOWNLOAD ERROR: {error}")

        if zip_path.exists():
            zip_path.unlink()

        return False


def main():

    DATASET_ROOT.mkdir(parents=True, exist_ok=True)

    print("=" * 65)
    print("AEGIS - EMERGENCY SCENARIOS DATA DOWNLOADER")
    print("=" * 65)

    results = {}

    for dataset_id, info in DATASETS.items():

        results[dataset_id] = download_and_extract(
            dataset_id,
            info
        )

    print("\n" + "=" * 65)
    print("FINAL DOWNLOAD REPORT")
    print("=" * 65)

    for dataset_id, success in results.items():

        status = "SUCCESS" if success else "FAILED"

        print(f"{dataset_id}: {status}")

    print(f"\nMain folder: {DATASET_ROOT}")


if __name__ == "__main__":
    main()
