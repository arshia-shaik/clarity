import pandas as pd
import pytest

from clarity import guard, upload

SAMPLE = """Invoice Date,Client,Contact Email,Service,Region,Hours,Amount
""" + "\n".join(
    f"2026-{m:02d}-{d:02d},{client},{client.split()[0].lower()}@example.com,{service},{region},{hours},\"${hours * rate:,.2f}\""
    for m in range(1, 13)
    for i, (d, client, service, region, rate) in enumerate((
        (4, "Northwind Foods", "Consulting", "Europe", 150), (9, "Bluebird Clinic", "Support", "Americas", 95),
        (15, "Harbor Logistics", "Data engineering", "Europe", 175), (21, "Juniper Hotels", "Training", "Asia", 120),
        (26, "Bluebird Clinic", "Consulting", "Americas", 150)))
    for hours in [8 + (m * 7 + i * 11) % 30])


def test_sample_is_cleaned_and_masked():
    df, masked, dupes = upload.prepare(SAMPLE.encode())
    assert list(df) == ["invoice_date", "client", "contact_email", "service", "region", "hours", "amount"]
    assert masked == ["contact_email"] and dupes == 0
    assert pd.api.types.is_datetime64_any_dtype(df.invoice_date) and pd.api.types.is_numeric_dtype(df.amount)
    con = upload.connect(df)
    emails = upload.query(con, "SELECT contact_email FROM your_data").contact_email
    assert (emails == "****@example.com").all()  # the real addresses never reach the database
    assert "****" not in upload.context(df, masked) and "contact_email" not in upload.context(df, masked)


@pytest.mark.parametrize("raw", [
    b"a;b\n1;x\n2;y\n",
    b"a\tb\n1\tx\n2\ty\n",
    "a,b\n1,caf\xe9\n2,y\n".encode("cp1252"),
    "\ufeffa,b\n1,x\n2,y\n".encode(),
])
def test_common_csv_variants(raw):
    df, *_ = upload.prepare(raw)
    assert list(df) == ["a", "b"] and len(df) == 2


@pytest.mark.parametrize("raw", [b"", b"  \n", b"a,b\n", b"PK\x03\x04\x00\x00\x00binary", b"a,b\n1,2\n1,2,3,4\n"])
def test_bad_files_get_a_clear_message(raw):
    with pytest.raises(upload.UploadError):
        upload.prepare(raw)


def test_awkward_columns_stay_queryable():
    raw = b'Total ($),Total ($),2024 sales,"x"" ; DROP TABLE y",,zip\n1,2,3,a,5,01234\n4,5,6,b,8,09876\n'
    df, masked, _ = upload.prepare(raw)
    con = upload.connect(df)
    assert len(set(df)) == df.shape[1]
    for c in df:
        sql, _ = guard.validate_sql(upload.build_sql(c, "Count", c), True, allowed={upload.TABLE})
        assert len(upload.query(con, sql)) == 2


def test_leading_zeros_and_phones():
    df, masked, _ = upload.prepare(b"ref,contact,n\n00123,+1 415 555 0100,1\n00456,+1 415 555 0199,2\n")
    assert masked == ["contact"] and df.contact.tolist() == ["****", "****"]


def test_each_upload_is_isolated():
    a = upload.connect(upload.prepare(b"a\n1\n2\n")[0])
    b = upload.connect(upload.prepare(b"b\n3\n")[0])
    assert list(upload.query(a, "SELECT * FROM your_data")) == ["a"]
    assert list(upload.query(b, "SELECT * FROM your_data")) == ["b"]


def test_limits():
    with pytest.raises(upload.UploadError):
        upload.prepare(("a\n" + "1\n" * (upload.MAX_ROWS + 1)).encode())
