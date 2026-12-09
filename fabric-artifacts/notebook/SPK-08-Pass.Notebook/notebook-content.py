# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   }
# META }

# CELL ********************

orders = spark.table("sales").count()
logger = spark._jvm.org.apache.log4j.LogManager.getLogger("PySparkLogger")
logger.info(f"orders: {orders}")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
