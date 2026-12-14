from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, defer

from .database import Application, Job, get_db
from .identity import Identity, current_user
from .messaging import queue_application_event

DB = Annotated[Session, Depends(get_db)]

router = APIRouter(tags=['Jobs and applications'])
CurrentUser = Annotated[Identity, Depends(current_user)]
Stage = Literal['Applied', 'Reviewing', 'Interview', 'Offer', 'Rejected']


def require_role(user, role):
    if user.role != role:
        raise HTTPException(403, 'This action is not available for your account type.')


class JobInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=2, max_length=120)
    location: str = Field(min_length=2, max_length=120)
    mode: Literal['Remote', 'Hybrid', 'On-site']
    type: Literal['Full-time', 'Part-time', 'Internship']
    level: Literal['Junior', 'Mid-level', 'Senior']
    salary: str = Field(default='Not specified', max_length=80)
    description: str = Field(min_length=20, max_length=10000)
    skills: str = Field(default='', max_length=300)


class JobOut(JobInput):
    id: int
    employer_id: int
    company: str
    is_open: bool
    created_at: datetime


class ApplicationOut(BaseModel):
    id: int
    job_id: int
    stage: Stage
    note: str
    interview_at: datetime | None
    created_at: datetime
    job: JobOut
    candidate_name: str
    candidate_email: str


def job_out(job):
    fields = JobInput.model_fields
    return JobOut(**{key: getattr(job, key) for key in fields}, id=job.id,
                  employer_id=job.employer_id, company=job.company,
                  is_open=job.is_open, created_at=job.created_at)


def application_out(application, job):
    return ApplicationOut(id=application.id, job_id=job.id, stage=application.stage,
                          note=application.note, interview_at=application.interview_at,
                          created_at=application.created_at, job=job_out(job),
                          candidate_name=application.candidate_name, candidate_email=application.candidate_email)


def owned_job(db, job_id, user):
    require_role(user, 'employer')
    job = db.get(Job, job_id)
    if not job or job.employer_id != user.id:
        raise HTTPException(404, 'Job not found.')
    return job


@router.get('/jobs', response_model=list[JobOut])
def list_jobs(db: DB):
    jobs = db.scalars(select(Job).where(Job.is_open.is_(True))
                      .order_by(Job.created_at.desc(), Job.id.desc()))
    return [job_out(job) for job in jobs]


@router.get('/employer/jobs', response_model=list[JobOut])
def employer_jobs(user: CurrentUser, db: DB):
    require_role(user, 'employer')
    return [job_out(job) for job in db.scalars(select(Job).where(Job.employer_id == user.id)
                                                    .order_by(Job.created_at.desc(), Job.id.desc()))]


@router.post('/jobs', response_model=JobOut, status_code=201)
def create_job(data: JobInput, user: CurrentUser, db: DB):
    require_role(user, 'employer')
    job = Job(**data.model_dump(), employer_id=user.id, company=user.company_name or user.name)
    db.add(job)
    db.commit()
    return job_out(job)


@router.put('/jobs/{job_id}', response_model=JobOut)
def edit_job(job_id: int, data: JobInput, user: CurrentUser, db: DB):
    job = owned_job(db, job_id, user)
    for key, value in data.model_dump().items():
        setattr(job, key, value)
    db.commit()
    return job_out(job)


class JobStatus(BaseModel):
    is_open: bool


@router.patch('/jobs/{job_id}/status', response_model=JobOut)
def job_status(job_id: int, data: JobStatus, user: CurrentUser, db: DB):
    job = owned_job(db, job_id, user)
    job = db.scalar(select(Job).where(Job.id == job.id).with_for_update())
    job.is_open = data.is_open
    db.commit()
    return job_out(job)


@router.post('/jobs/{job_id}/applications', response_model=ApplicationOut, status_code=201)
def apply(job_id: int, user: CurrentUser, db: DB,
          cv: Annotated[UploadFile, File()], note: Annotated[str, Form(max_length=3000)] = ''):
    require_role(user, 'seeker')
    job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
    if not job:
        raise HTTPException(404, 'Job not found.')
    if not job.is_open:
        raise HTTPException(409, 'This role is closed to new applications.')
    content = cv.file.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(413, 'CV must be 5 MB or smaller.')
    if not content.startswith(b'%PDF-'):
        raise HTTPException(422, 'Please upload a PDF CV.')
    application = Application(job_id=job.id, seeker_id=user.id, cv=content, note=note.strip(),
                              candidate_name=user.name, candidate_email=user.email)
    db.add(application)
    try:
        db.flush()
        queue_application_event(db, application, job)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'You have already applied for this role.')
    return application_out(application, job)


@router.get('/applications', response_model=list[ApplicationOut])
def list_applications(user: CurrentUser, db: DB):
    statement = (select(Application, Job).options(defer(Application.cv))
                 .join(Job, Application.job_id == Job.id))
    statement = statement.where(Job.employer_id == user.id) if user.role == 'employer' else statement.where(Application.seeker_id == user.id)
    return [application_out(*row) for row in db.execute(statement.order_by(Application.created_at.desc(), Application.id.desc())).all()]


class StageUpdate(BaseModel):
    stage: Stage
    interview_at: datetime | None = None

    @field_validator('interview_at')
    @classmethod
    def timezone_required(cls, value):
        if value is not None and value.tzinfo is None:
            raise ValueError('Interview time must include its timezone.')
        return value

    @model_validator(mode='after')
    def interview_required(self):
        if self.stage == 'Interview' and self.interview_at is None:
            raise ValueError('Select an interview date and time.')
        if self.stage != 'Interview':
            self.interview_at = None
        return self


@router.patch('/applications/{application_id}', response_model=ApplicationOut)
def update_application(application_id: int, data: StageUpdate, user: CurrentUser, db: DB):
    require_role(user, 'employer')
    application = db.get(Application, application_id)
    if not application:
        raise HTTPException(404, 'Application not found.')
    job = owned_job(db, application.job_id, user)
    application.stage = data.stage
    application.interview_at = data.interview_at
    db.commit()
    return application_out(application, job)


@router.get('/applications/{application_id}/cv')
def download_cv(application_id: int, user: CurrentUser, db: DB):
    application = db.get(Application, application_id)
    job = db.get(Job, application.job_id) if application else None
    if not application or (application.seeker_id != user.id and job.employer_id != user.id):
        raise HTTPException(404, 'CV not found.')
    return Response(application.cv, media_type='application/pdf', headers={
        'Content-Disposition': f'attachment; filename="cv-{application.id}.pdf"',
        'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-store',
    })
