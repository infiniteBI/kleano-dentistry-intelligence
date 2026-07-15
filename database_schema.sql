
CREATE TABLE patient (
    PatNum BIGINT PRIMARY KEY,
    LName VARCHAR(100),
    FName VARCHAR(100),
    PatStatus TINYINT,
    Gender TINYINT,
    Birthdate DATE,

    Address VARCHAR(100),
    Address2 VARCHAR(100),
    City VARCHAR(100),
    State VARCHAR(2),
    Zip VARCHAR(10),

    HmPhone VARCHAR(30),
    CellPhone VARCHAR(30),
    Email VARCHAR(100),

    Guarantor BIGINT,

    ClinicNum BIGINT,

    HasIns TINYINT,

    DateCreated DATETIME
);

clinic
CREATE TABLE clinic (
    ClinicNum BIGINT PRIMARY KEY,

    Description VARCHAR(255),
    Abbr VARCHAR(255),

    Address VARCHAR(255),
    Address2 VARCHAR(255),

    City VARCHAR(255),
    State VARCHAR(2),
    Zip VARCHAR(10),

    Phone VARCHAR(20),
    Email VARCHAR(255)
);

provider
CREATE TABLE provider (
    ProvNum BIGINT PRIMARY KEY,

    LName VARCHAR(100),
    FName VARCHAR(100),

    Specialty BIGINT,

    Birthdate DATE,

    TakeINS TINYINT,

    Status TINYINT,

    ClinicNum BIGINT
);

appointment
CREATE TABLE appointment (
    AptNum BIGINT PRIMARY KEY,

    PatNum BIGINT,

    AptStatus TINYINT,

    AptDateTime DATETIME,

    ClinicNum BIGINT,

    UserNumEntry BIGINT,

    DateEntry DATETIME,

    ConfirmStatus TINYINT,

    AptLengthMinutes INT,

    IsNewPatient TINYINT,

    ReminderSMS TINYINT,

    ReminderCall TINYINT,

    LeadTimeDays INT,

    FOREIGN KEY (PatNum)
        REFERENCES patient(PatNum)
);

procedurelist
CREATE TABLE procedurelist (
    ProcNum BIGINT PRIMARY KEY,

    PatNum BIGINT,

    AptNum BIGINT,

    ProcDate DATE,

    ProcFee DECIMAL(10,2),

    ProcStatus TINYINT,

    ProvNum BIGINT,

    ClinicNum BIGINT,

    CodeNum BIGINT,

    DateEntry DATETIME
);

procedurecode
CREATE TABLE procedurecode (
    CodeNum BIGINT PRIMARY KEY,

    Descript VARCHAR(255),

    AbbrDesc VARCHAR(50)
);

user_tb
CREATE TABLE user_tb (
    UserNum BIGINT PRIMARY KEY,

    UserName VARCHAR(255),

    Password VARCHAR(255),

    UserGroupNum BIGINT,

    ClinicNum BIGINT
);

Call History Table
CREATE TABLE call_history (
    CallNum BIGINT PRIMARY KEY,

    PatNum BIGINT,

    AptNum BIGINT,

    CallDateTime DATETIME,

    CallResult TINYINT,

    AgentID BIGINT
);

SMS Reminder History
CREATE TABLE reminder_history (
    ReminderNum BIGINT PRIMARY KEY,

    AptNum BIGINT,

    SentDate DATETIME,

    ReminderType TINYINT,

    Delivered TINYINT
);

CREATE TABLE claim (
    ClaimNum BIGINT PRIMARY KEY,
    PatNum BIGINT,
    ProcNum BIGINT,
    ClinicNum BIGINT,
    CarrierName VARCHAR(100),
    ClaimType TINYINT,        -- 1=Primary, 2=Secondary
    DateSent DATE,
    DateReceived DATE,
    ClaimStatus TINYINT,      -- 1=Sent, 2=Approved, 3=Denied, 4=Partial, 5=Pending
    BilledAmount DECIMAL(10,2),
    AllowedAmount DECIMAL(10,2),
    PaidAmount DECIMAL(10,2),
    DenialReasonCode VARCHAR(20),  -- NULL unless denied
    FOREIGN KEY (PatNum) REFERENCES patient(PatNum),
    FOREIGN KEY (ProcNum) REFERENCES procedurelist(ProcNum)
);


CREATE TABLE payment (
PaymentNum BIGINT PRIMARY KEY,
PatNum BIGINT NOT NULL,
ProcNum BIGINT NOT NULL,
ClinicNum BIGINT NOT NULL,

PaymentDate DATE NOT NULL,

PaymentMethod VARCHAR(30),

Amount DECIMAL(10,2),

PaymentSource TINYINT, -- 1=Patient,2=Insurance

FOREIGN KEY (PatNum)
REFERENCES patient(PatNum),

FOREIGN KEY (ProcNum)
REFERENCES procedurelist(ProcNum),

FOREIGN KEY (ClinicNum)
REFERENCES clinic(ClinicNum)
); 
