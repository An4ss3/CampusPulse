-- Jeu synthétique exécuté exclusivement par Validate dans HSQLDB en mémoire.
CREATE SCHEMA dw AUTHORIZATION DBA;
CREATE TABLE dw.DimPeriode (
    PeriodeKey INT PRIMARY KEY, AnneeUniversitaire VARCHAR(20), CodeSemestre VARCHAR(5), Statut VARCHAR(12));
CREATE TABLE dw.DimFiliere (
    FiliereKey INT PRIMARY KEY, CodeFiliere VARCHAR(20), NomFiliere VARCHAR(100));
CREATE TABLE dw.DimModule (
    ModuleKey INT PRIMARY KEY, CodeModule VARCHAR(20), LibelleModule VARCHAR(150));
CREATE TABLE dw.FactResultatSemestre (
    IDInscription VARCHAR(20) PRIMARY KEY, PeriodeKey INT, FiliereKey INT,
    IsHistorique INT, CibleEligible INT, DecisionHistorique VARCHAR(12), MoyenneSemestre DECIMAL(12,8));
CREATE TABLE dw.FactPerformanceModule (
    IDInscription VARCHAR(20), PeriodeKey INT, FiliereKey INT, ModuleKey INT,
    NoteCC DECIMAL(5,2), NoteTP DECIMAL(5,2), NoteExamen DECIMAL(5,2), NoteFinaleModule DECIMAL(9,6),
    NbSeances SMALLINT, NbAbsences SMALLINT, QualiteAssiduite VARCHAR(24),
    PRIMARY KEY (IDInscription, ModuleKey));
CREATE VIEW dw.vw_ResultatSemestre AS
    SELECT r.*, p.AnneeUniversitaire, p.CodeSemestre, f.CodeFiliere, f.NomFiliere
    FROM dw.FactResultatSemestre r
    JOIN dw.DimPeriode p ON p.PeriodeKey = r.PeriodeKey
    JOIN dw.DimFiliere f ON f.FiliereKey = r.FiliereKey;
CREATE VIEW dw.vw_PerformanceModule AS
    SELECT r.*, p.AnneeUniversitaire, p.CodeSemestre, p.Statut, f.CodeFiliere, f.NomFiliere,
           m.CodeModule, m.LibelleModule
    FROM dw.FactPerformanceModule r
    JOIN dw.DimPeriode p ON p.PeriodeKey = r.PeriodeKey
    JOIN dw.DimFiliere f ON f.FiliereKey = r.FiliereKey
    JOIN dw.DimModule m ON m.ModuleKey = r.ModuleKey;
INSERT INTO dw.DimPeriode VALUES
    (1,'2022-2023','S1','Cloturee'), (2,'2022-2023','S2','Cloturee'),
    (3,'2023-2024','S3','Cloturee'), (4,'2023-2024','S4','Cloturee'),
    (5,'2024-2025','S5','En_cours'), (6,'2025-2026','S6','Cloturee');
INSERT INTO dw.DimFiliere VALUES (1,'DATA','Sciences des données'), (2,'INFO','Informatique');
INSERT INTO dw.DimModule VALUES
    (1,'DAT101','Statistiques appliquées'), (2,'DAT102','Analyse des données et intégration des systèmes décisionnels'),
    (3,'INF101','Algorithmique'), (4,'DAT501','Apprentissage automatique'), (5,'INF501','Optimisation');
INSERT INTO dw.FactResultatSemestre VALUES
    ('A1',1,1,1,1,'Admis',15), ('A2',1,1,1,0,NULL,NULL), ('A3',1,2,1,1,'Non admis',9),
    ('B1',2,1,1,1,'Admis',13), ('B2',2,2,1,1,'Admis',14),
    ('C1',3,1,1,1,'Non admis',10), ('C2',3,2,1,1,'Admis',14),
    ('D1',4,1,1,1,'Admis',15), ('D2',4,2,1,0,NULL,NULL),
    ('E1',5,1,1,1,'Admis',20), ('E2',5,2,0,0,NULL,NULL);
INSERT INTO dw.FactPerformanceModule VALUES
    ('A1',1,1,1,10,15,10,11,10,4,'OK'),
    ('A2',1,1,1,NULL,9,NULL,NULL,12,NULL,'ABSENCES_MANQUANTES'),
    ('A1',1,1,2,12,11,15,13.30,30,3,'OK'),
    ('A3',1,2,3,12,10,7,9.10,8,0,'OK'),
    ('B1',2,1,1,12,14,10,11.40,10,1,'OK'), ('B2',2,2,3,12,14,10,11.40,10,0,'OK'),
    ('C1',3,1,1,12,14,10,11.40,10,1,'OK'), ('C2',3,2,3,12,14,10,11.40,10,0,'OK'),
    ('D1',4,1,1,12,14,10,11.40,10,1,'OK'), ('D2',4,2,3,12,14,10,11.40,10,0,'OK'),
    ('E1',5,1,4,12,10,20,15.60,9,3,'OK'), ('E2',5,2,5,14,8,NULL,NULL,NULL,NULL,'LIGNE_ABSENTE');
