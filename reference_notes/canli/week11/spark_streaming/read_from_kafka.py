# imports
from pyspark.sql import SparkSession, functions as F


accessKeyId='dataops'
secretAccessKey='Ankara06'
# Create spark session
spark = (SparkSession.builder
         .config("spark.hadoop.fs.s3a.access.key", accessKeyId)
                 .config("spark.hadoop.fs.s3a.secret.key", secretAccessKey)
                 .config("spark.hadoop.fs.s3a.path.style.access", True)
                 .config("spark.hadoop.fs.s3a.impl", "org.apache.hadoop.fs.s3a.S3AFileSystem")
                 .config("spark.hadoop.fs.s3a.endpoint", "http://rustfs:9000")
         .getOrCreate())



# read data stream
df = spark \
  .readStream \
  .format("kafka") \
  .option("kafka.bootstrap.servers", "kafka:29092") \
  .option("subscribe", "topic1") \
  .load()

spark.sparkContext.setLogLevel("ERROR")

# de-seriliazation
df1 = df.selectExpr("CAST(key AS STRING)", "CAST(value AS STRING)")

# Transformations, filter, clean etc.
# Uppercase all value
df2 = df1.selectExpr("UPPER(value) AS value")



# Sink (write to target)
checkpointDir = "s3a://stream-states/read_kafka_topic1"

# query = (
#     df2.writeStream.format("console").outputMode("append")
#     .trigger(processingTime="5 second")
#     .option("numRows",4)
#     .option("truncate", False)
#     .option("checkpointLocation", checkpointDir)
#     .start()
# )

query = (
   df2.writeStream
.format("kafka")
  .option("kafka.bootstrap.servers", "kafka:29092")
  .option("topic", "topic2")
  .option("checkpointLocation", checkpointDir)
  .start()
)

query.awaitTermination()