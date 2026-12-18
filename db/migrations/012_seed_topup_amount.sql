SET XACT_ABORT ON;
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
GO
BEGIN TRANSACTION;
INSERT INTO dbo.service_input_fields (service_id, field_name, label, data_type, is_required)
SELECT s.id, 'amount', 'Top-up Amount', 'NUMBER', 1
FROM dbo.biller_services s JOIN dbo.billers b ON b.id = s.biller_id
WHERE b.code = 'TOPUPNET' AND s.code = 'MOBILE_TOPUP'
AND NOT EXISTS (SELECT 1 FROM dbo.service_input_fields f WHERE f.service_id = s.id AND f.field_name = 'amount');
COMMIT TRANSACTION;
GO
