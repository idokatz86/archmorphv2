resource "aws_db_instance" "orders" {
  identifier = "orders"
  engine     = "postgres"
  multi_az   = true
}

resource "aws_s3_bucket" "receipts" {
  bucket = "shop-receipts"
}

resource "aws_sqs_queue" "paid" {
  name = "paid-orders"
}

resource "aws_lambda_event_source_mapping" "paid" {
  event_source_arn = aws_sqs_queue.paid.arn
  function_name    = aws_lambda_function.receipt.arn
}
