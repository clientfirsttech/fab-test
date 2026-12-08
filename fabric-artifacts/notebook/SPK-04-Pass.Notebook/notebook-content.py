# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   }
# META }

# CELL ********************

from pyspark.sql.types import StringType, StructField, StructType
order_schema = StructType([StructField("id", StringType())])
orders = spark.read.schema(order_schema).json("Files/raw/orders.json")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
