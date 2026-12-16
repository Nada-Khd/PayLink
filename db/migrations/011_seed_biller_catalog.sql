SET XACT_ABORT ON;
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
GO
BEGIN TRANSACTION;
DECLARE @catalog TABLE (
    biller_code VARCHAR(50), biller_name NVARCHAR(150), protocol VARCHAR(30),
    base_url VARCHAR(500), service_code VARCHAR(50), service_name NVARCHAR(150),
    fee_name NVARCHAR(100), field_name VARCHAR(100), label NVARCHAR(150), data_type VARCHAR(30)
);
INSERT INTO @catalog VALUES
('ELECTROCO','ElectroCo','REST_JSON','http://electroco:8000','ELECTRICITY','Electricity Payment','ELECTRICITY','account_number','Account Number','TEXT'),
('AQUACO','AquaCo','SOAP_XML','http://aquaco:8000','WATER','Water Payment','WATER','account_number','Water Account Number','TEXT'),
('TOPUPNET','TopUpNet','ASYNC_JSON','http://topupnet:8000','MOBILE_TOPUP','Mobile Top-up','MOBILE','phone_number','Mobile Phone Number','PHONE');

INSERT INTO dbo.billers (code,name,protocol,base_url,timeout_seconds,is_active)
SELECT c.biller_code,c.biller_name,c.protocol,c.base_url,10,1
FROM @catalog c
WHERE NOT EXISTS (SELECT 1 FROM dbo.billers b WHERE b.code=c.biller_code);

IF EXISTS (SELECT 1 FROM @catalog c WHERE NOT EXISTS
    (SELECT 1 FROM dbo.fee_rules f WHERE f.name=c.fee_name AND f.is_active=1))
    THROW 50027, 'Active default catalog fee rule is missing.', 1;

INSERT INTO dbo.biller_services (biller_id,fee_rule_id,code,name,min_amount,max_amount,is_active)
SELECT b.id,f.id,c.service_code,c.service_name,5.00,10000.00,1
FROM @catalog c JOIN dbo.billers b ON b.code=c.biller_code
CROSS APPLY (SELECT TOP (1) id FROM dbo.fee_rules WHERE name=c.fee_name AND is_active=1 ORDER BY id DESC) f
WHERE NOT EXISTS (SELECT 1 FROM dbo.biller_services s WHERE s.biller_id=b.id AND s.code=c.service_code);

UPDATE s SET fee_rule_id=f.id
FROM dbo.biller_services s JOIN dbo.billers b ON b.id=s.biller_id
JOIN @catalog c ON c.biller_code=b.code AND c.service_code=s.code
CROSS APPLY (SELECT TOP (1) id FROM dbo.fee_rules WHERE name=c.fee_name AND is_active=1 ORDER BY id DESC) f
WHERE s.fee_rule_id IS NULL;

INSERT INTO dbo.service_input_fields (service_id,field_name,label,data_type,is_required)
SELECT s.id,c.field_name,c.label,c.data_type,1
FROM @catalog c JOIN dbo.billers b ON b.code=c.biller_code
JOIN dbo.biller_services s ON s.biller_id=b.id AND s.code=c.service_code
WHERE NOT EXISTS (SELECT 1 FROM dbo.service_input_fields i WHERE i.service_id=s.id AND i.field_name=c.field_name);
COMMIT TRANSACTION;
GO
