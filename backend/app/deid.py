"""DICOM de-identification based on a subset of the DICOM PS3.15 Annex E Basic Profile.

Every dataset is stripped of direct identifiers before anything is written to disk.
Original uploads are deleted once the anonymised copy exists.
"""
import hashlib

import pydicom
from pydicom.dataset import Dataset

# Tags removed outright (keyword names, PS3.15 Basic Profile "X" actions)
REMOVE_TAGS = [
    "PatientBirthTime", "PatientAddress", "PatientTelephoneNumbers", "OtherPatientIDs",
    "OtherPatientNames", "OtherPatientIDsSequence", "PatientMotherBirthName", "MilitaryRank",
    "BranchOfService", "MedicalRecordLocator", "EthnicGroup", "Occupation", "AdditionalPatientHistory",
    "PatientComments", "ReferringPhysicianAddress", "ReferringPhysicianTelephoneNumbers",
    "InstitutionAddress", "InstitutionalDepartmentName", "PhysiciansOfRecord",
    "PerformingPhysicianName", "NameOfPhysiciansReadingStudy", "OperatorsName",
    "AdmittingDiagnosesDescription", "DerivationDescription", "RequestingPhysician",
    "ScheduledPerformingPhysicianName", "PerformedLocation", "StationName", "DeviceSerialNumber",
    "PlateID", "RequestAttributesSequence", "ContentCreatorName", "IssuerOfPatientID",
    "PatientInsurancePlanCodeSequence", "CountryOfResidence", "RegionOfResidence",
    "CurrentPatientLocation", "PatientState", "ImageComments", "FrameComments",
    "PersonName", "ResponsiblePerson", "ResponsibleOrganization",
]

# Tags replaced with an empty / dummy value ("Z" / "D" actions)
BLANK_TAGS = [
    "PatientBirthDate", "ReferringPhysicianName", "AccessionNumber", "StudyID",
    "InstitutionName", "StudyDate", "SeriesDate", "AcquisitionDate", "ContentDate",
    "StudyTime", "SeriesTime", "AcquisitionTime", "ContentTime",
]

# UIDs are re-mapped deterministically so series still group together after anonymisation
UID_TAGS = ["StudyInstanceUID", "SeriesInstanceUID", "SOPInstanceUID", "FrameOfReferenceUID",
            "MediaStorageSOPInstanceUID"]

UID_ROOT = "2.25."


def _remap_uid(uid: str, salt: str) -> str:
    digest = hashlib.sha256(f"{salt}:{uid}".encode()).hexdigest()
    return UID_ROOT + str(int(digest[:30], 16))


def pseudonym(study_id: str) -> str:
    return "ANON-" + study_id[:8].upper()


def deidentify(ds: Dataset, study_id: str) -> Dataset:
    """Return the dataset with PHI removed (mutates and returns `ds`)."""
    ps = pseudonym(study_id)
    ds.remove_private_tags()

    for kw in REMOVE_TAGS:
        if kw in ds:
            delattr(ds, kw)
    for kw in BLANK_TAGS:
        if kw in ds:
            setattr(ds, kw, "")

    ds.PatientName = ps
    ds.PatientID = ps
    # Age/sex are kept only as coarse values useful for planning context
    if "PatientAge" in ds and ds.PatientAge:
        try:
            age = int(str(ds.PatientAge)[:3])
            ds.PatientAge = f"{min(age, 89):03d}Y"  # HIPAA: ages >89 aggregated
        except ValueError:
            ds.PatientAge = ""

    for kw in UID_TAGS:
        if kw in ds and ds.get(kw):
            setattr(ds, kw, _remap_uid(str(ds.get(kw)), study_id))
    if getattr(ds, "file_meta", None) is not None and "MediaStorageSOPInstanceUID" in ds.file_meta:
        ds.file_meta.MediaStorageSOPInstanceUID = _remap_uid(
            str(ds.file_meta.MediaStorageSOPInstanceUID), study_id
        )

    # Walk sequences: any PN (person name) element anywhere gets blanked
    def _scrub(dataset, elem):
        if elem.VR == "PN":
            elem.value = ""
    ds.walk(_scrub)
    ds.PatientName = ps

    ds.PatientIdentityRemoved = "YES"
    ds.DeidentificationMethod = "HoloSurg-X PS3.15 Basic Profile (subset)"
    return ds


def has_phi(ds: Dataset) -> list[str]:
    """Return identifying keywords that are still populated (used by tests and the audit endpoint)."""
    leaks = []
    for kw in REMOVE_TAGS:
        if kw in ds and ds.get(kw):
            leaks.append(kw)
    for kw in ("PatientBirthDate", "AccessionNumber", "InstitutionName", "ReferringPhysicianName"):
        if ds.get(kw):
            leaks.append(kw)
    return leaks


def read_dataset(path) -> Dataset | None:
    try:
        return pydicom.dcmread(str(path), force=True)
    except Exception:
        return None
