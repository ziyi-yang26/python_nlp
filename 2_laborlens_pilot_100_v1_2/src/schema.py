"""一份欄位定義同時用於逐列嚴格驗證與匯出 JSON Schema。"""
from typing import Literal, Annotated
from pydantic import BaseModel, ConfigDict, Field
from .sample_data import BASE, save_json

class Record(BaseModel):
    model_config=ConfigDict(extra='forbid', strict=True)

class Evidence(Record):
    sentence_id: int
    section_id: int
    section: str
    evidence: str
    evidence_start: int
    evidence_end: int

Level=Literal['MENTIONED','REQUIRED','PREFERRED','UNSPECIFIED']

class Skill(Record):
    sentence_id: int|None
    section_id: int|None
    section: str
    evidence: str
    evidence_start: int|None
    evidence_end: int|None
    skill_id: str
    skill_name_zh: str
    skill_type: Literal['TOOL','PLATFORM','METHOD','CAPABILITY']
    dictionary_version: str
    skill_source: Literal['DESCRIPTION','PC_SKILLS']
    sources: list[Literal['DESCRIPTION','PC_SKILLS']]
    confidence_level: Literal['HIGH','MEDIUM']
    evidence_count: int
    pc_code: str|None
    skill: str
    skill_group: str
    raw_skill: str
    demand_level: Level
    possible_alternative: bool
    method: Literal['REGEX','CONTEXT_RULE','EXACT_ALIAS']

class Soft(Evidence):
    soft_skill_id: Annotated[int, Field(ge=1,le=13)]
    soft_skill: str
    evidence_type: Literal['IMPLICIT','EXPLICIT']

class Certification(Evidence):
    name: str
    demand_level: Literal['REQUIRED','MENTIONED','PREFERRED','EXCLUDED']

class Years(Record):
    minimum: int
    maximum: int|None
    kind: Literal['RELATED','SPECIFIC','ALTERNATIVE','PREFERRED']
    basis: Literal['TEXT','CODE_104']
    evidence: str

class Qualification(Record):
    minimum_degree: Literal['UNKNOWN','NO_REQUIREMENT','HIGH_SCHOOL','ASSOCIATE','BACHELOR','MASTER','DOCTORATE']
    education_evidence: str
    majors: list[str]
    certifications: list[Certification]
    experience: list[Years]
    minimum_years: int|None
    maximum_years: int|None
    years_status: Literal['MINIMUM','NO_REQUIREMENT','UNKNOWN']
    years_basis: Literal['CODE_104','TEXT','UNKNOWN']

class Work(Record):
    work_mode: Literal['REMOTE','ON_SITE','HYBRID','UNKNOWN']
    mode_evidence: str
    employment_type: Literal['FULL_TIME','PART_TIME','CONTRACT','INTERNSHIP','UNKNOWN']

class Classification(Record):
    category_id: Annotated[int,Field(ge=1,le=17)]
    category_name: str
    reason: str
    method: Literal['AI_SILVER']
    seniority: str

class Source104(Record):
    version: str
    optionEdu: str|None
    period: int|None
    remoteWorkType: int|None
    jobRo: str|None
    degree: str
    period_status: Literal['MINIMUM','NO_REQUIREMENT','UNKNOWN']
    years: int|None
    remote_hint: Literal['UNKNOWN','REMOTE','HYBRID']
    hours_hint: Literal['UNKNOWN','FULL_TIME','PART_TIME']

class Job(Record):
    source_104: Source104|None
    job_uid: str
    ref: str
    platform: Literal['104','HF']
    source: str
    title: str
    classification: Classification
    schema_version: str
    input_hash: str
    status: Literal['COMPLETED','OUT_OF_SCOPE']
    hard_skills: list[Skill]
    soft_skills: list[Soft]
    qualification: Qualification|None
    work: Work|None
    review: list[str]

def export():
    for name,cls in [('job_analysis',Job),('source_104',Source104),('job_classification',Classification),('hard_skills',Skill),
                     ('qualifications',Qualification),('soft_skills',Soft),('work_mode',Work)]:
        save_json(BASE/'schemas'/f'{name}.schema.json',{'$schema':'https://json-schema.org/draft/2020-12/schema',**cls.model_json_schema()})
