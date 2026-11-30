import pytest

from jobcollector.sources import ats_urls
from jobcollector.sources.ats_urls import AtsLink


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (
            "https://rbc.wd3.myworkdayjobs.com/en-US/RBCGLOBAL1/job/Toronto-ON-CAN/"
            "Senior-Data-Engineer_R-0000123456",
            AtsLink(
                "workday",
                "rbc",
                "rbcglobal1/senior-data-engineer_r-0000123456",
                "https://rbc.wd3.myworkdayjobs.com/en-US/RBCGLOBAL1/job/Toronto-ON-CAN/"
                "Senior-Data-Engineer_R-0000123456",
            ),
        ),
        (
            "https://td.wd3.myworkdayjobs.com/TD_Bank_Careers/job/Toronto-Ontario/"
            "Software-Engineer_R_1234567-1/apply?source=google",
            AtsLink(
                "workday",
                "td",
                "td_bank_careers/software-engineer_r_1234567-1",
                "https://td.wd3.myworkdayjobs.com/TD_Bank_Careers/job/Toronto-Ontario/"
                "Software-Engineer_R_1234567-1",
            ),
        ),
        (
            "https://jobs.smartrecruiters.com/BoschGroup/744000012345678-software-engineer-java",
            AtsLink(
                "smartrecruiters",
                "BoschGroup",
                "744000012345678",
                "https://jobs.smartrecruiters.com/BoschGroup/744000012345678-software-engineer-java",
            ),
        ),
        (
            "https://job-boards.greenhouse.io/acme/jobs/4567890?gh_src=abc",
            AtsLink("greenhouse", "acme", "4567890", "https://job-boards.greenhouse.io/acme/jobs/4567890"),
        ),
        (
            "http://www.boards.greenhouse.io/acme/jobs/4567890#app",
            AtsLink("greenhouse", "acme", "4567890", "https://boards.greenhouse.io/acme/jobs/4567890"),
        ),
        (
            "https://jobs.lever.co/acme/0a1b2c3d-4e5f-6789-abcd-ef0123456789/apply",
            AtsLink(
                "lever",
                "acme",
                "0a1b2c3d-4e5f-6789-abcd-ef0123456789",
                "https://jobs.lever.co/acme/0a1b2c3d-4e5f-6789-abcd-ef0123456789",
            ),
        ),
        (
            "https://jobs.ashbyhq.com/acme/0a1b2c3d-4e5f-6789-abcd-ef0123456789?utm_source=x",
            AtsLink(
                "ashby",
                "acme",
                "0a1b2c3d-4e5f-6789-abcd-ef0123456789",
                "https://jobs.ashbyhq.com/acme/0a1b2c3d-4e5f-6789-abcd-ef0123456789",
            ),
        ),
    ],
)
def test_recognizes_postings(url: str, expected: AtsLink) -> None:
    assert ats_urls.parse(url) == expected


def test_workday_id_ignores_case_language_and_location() -> None:
    host = "https://manulife.wd3.myworkdayjobs.com"
    links = [
        ats_urls.parse(f"{host}/en-US/MFCJH_Jobs/job/Full-Stack-Engineer_JR26110433"),
        ats_urls.parse(f"{host}/fr-CA/mfcjh_jobs/job/Toronto-Ontario/Full-Stack-Engineer_JR26110433"),
    ]
    assert {link.external_id for link in links if link} == {
        "workday:manulife:mfcjh_jobs/full-stack-engineer_jr26110433"
    }


def test_same_posting_gets_same_id_from_different_links() -> None:
    plain = ats_urls.parse("https://jobs.lever.co/Acme/0a1b2c3d-4e5f-6789-abcd-ef0123456789")
    apply = ats_urls.parse("https://jobs.lever.co/acme/0a1b2c3d-4e5f-6789-abcd-ef0123456789/apply")
    assert plain and apply and plain.external_id == apply.external_id


@pytest.mark.parametrize(
    "url",
    [
        "https://rbc.wd3.myworkdayjobs.com/en-US/RBCGLOBAL1",  # listing page
        "https://jobs.smartrecruiters.com/BoschGroup",
        "https://boards.greenhouse.io/acme",
        "https://boards.greenhouse.io/embed/job_app?for=acme&token=4567890",
        "https://jobs.lever.co/acme",
        "https://jobs.ashbyhq.com/acme",
        "https://www.linkedin.com/jobs/view/123",
        "ftp://jobs.lever.co/acme/0a1b2c3d-4e5f-6789-abcd-ef0123456789",
        "not a url",
        "",
    ],
)
def test_other_pages_are_not_postings(url: str) -> None:
    assert ats_urls.parse(url) is None
