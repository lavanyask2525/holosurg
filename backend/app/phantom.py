"""Synthetic CT phantom written as a real DICOM series (with fake PHI to exercise de-identification).

Torso-like ellipse with skin/fat, a spine + ribs, a liver-like organ and an enhancing tumour.
"""
from pathlib import Path

import numpy as np
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import CTImageStorage, ExplicitVRLittleEndian, generate_uid


def make_phantom(shape=(120, 192, 192), spacing=(2.5, 1.6, 1.6), seed=0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    nz, ny, nx = shape
    z, y, x = np.meshgrid(
        (np.arange(nz) - nz / 2) * spacing[0],
        (np.arange(ny) - ny / 2) * spacing[1],
        (np.arange(nx) - nx / 2) * spacing[2],
        indexing="ij",
    )
    hu = np.full(shape, -1000.0)
    body = (x / 140) ** 2 + (y / 100) ** 2 <= 1
    hu[body] = -90  # fat
    muscle = (x / 128) ** 2 + (y / 88) ** 2 <= 1
    hu[muscle] = 45
    # lungs in the upper half
    for sx in (-1, 1):
        lung = ((x - sx * 60) / 45) ** 2 + ((y + 5) / 55) ** 2 + ((z - 60) / 90) ** 2 <= 1
        hu[lung & (z > 0)] = -850
    # liver-like organ (right side of patient = -x in LPS)
    liver = ((x + 45) / 70) ** 2 + ((y + 5) / 55) ** 2 + ((z + 45) / 70) ** 2 <= 1
    hu[liver] = 60
    # enhancing tumour inside the liver
    tumour = ((x + 55) / 16) ** 2 + ((y + 15) / 14) ** 2 + ((z + 40) / 18) ** 2 <= 1
    hu[tumour] = 140
    # spine: vertebral bodies every 30 mm
    spine = ((x / 18) ** 2 + ((y - 62) / 16) ** 2 <= 1) & ((z % 30) < 24)
    hu[spine] = 700
    canal = (x / 7) ** 2 + ((y - 62) / 6) ** 2 <= 1
    hu[canal & spine] = 30
    # ribs (thin elliptical shells every 25 mm in the upper half)
    shell = np.abs((x / 122) ** 2 + (y / 82) ** 2 - 1) < 0.04
    rib = shell & ((z % 25) < 6) & (z > -20) & (y > -60)
    hu[rib] = 600
    hu += rng.normal(0, 8, shape)
    return hu


def write_phantom_series(dest: Path, shape=(120, 192, 192), spacing=(2.5, 1.6, 1.6)) -> int:
    dest.mkdir(parents=True, exist_ok=True)
    hu = make_phantom(shape, spacing)
    study_uid, series_uid, for_uid = generate_uid(), generate_uid(), generate_uid()
    nz, ny, nx = shape
    for k in range(nz):
        meta = FileMetaDataset()
        meta.MediaStorageSOPClassUID = CTImageStorage
        meta.MediaStorageSOPInstanceUID = generate_uid()
        meta.TransferSyntaxUID = ExplicitVRLittleEndian
        ds = FileDataset(None, {}, file_meta=meta, preamble=b"\0" * 128)
        ds.SOPClassUID = CTImageStorage
        ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
        ds.StudyInstanceUID, ds.SeriesInstanceUID, ds.FrameOfReferenceUID = study_uid, series_uid, for_uid
        ds.Modality = "CT"
        # Fake PHI - must be removed by the pipeline
        ds.PatientName = "Doe^Jane"
        ds.PatientID = "MRN-0042"
        ds.PatientBirthDate = "19700101"
        ds.PatientAddress = "221B Baker Street"
        ds.InstitutionName = "Demo General Hospital"
        ds.ReferringPhysicianName = "House^Gregory"
        ds.AccessionNumber = "ACC123"
        ds.PatientSex = "F"
        ds.PatientAge = "056Y"
        ds.StudyDescription = "CT ABDOMEN WITH CONTRAST (synthetic phantom)"
        ds.SeriesDescription = "Axial 2.5mm"
        ds.BodyPartExamined = "ABDOMEN"
        ds.Manufacturer = "HoloSurg-X Phantom"
        ds.InstanceNumber = k + 1
        ds.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
        ds.ImagePositionPatient = [-(nx / 2) * spacing[2], -(ny / 2) * spacing[1], (k - nz / 2) * spacing[0]]
        ds.PixelSpacing = [spacing[1], spacing[2]]
        ds.SliceThickness = spacing[0]
        ds.Rows, ds.Columns = ny, nx
        ds.SamplesPerPixel = 1
        ds.PhotometricInterpretation = "MONOCHROME2"
        ds.BitsAllocated, ds.BitsStored, ds.HighBit = 16, 16, 15
        ds.PixelRepresentation = 1
        ds.RescaleIntercept, ds.RescaleSlope = 0, 1
        ds.PixelData = np.clip(hu[k], -1024, 3071).astype(np.int16).tobytes()
        ds.save_as(dest / f"slice_{k:04d}.dcm", enforce_file_format=True)
    return nz
