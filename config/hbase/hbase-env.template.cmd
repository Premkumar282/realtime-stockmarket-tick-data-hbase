@echo off
@rem Portable HBase environment configuration template
set JAVA_HOME=__JAVA_HOME__
set JAVA_LIBRARY_PATH=__HADOOP_BIN__
set HBASE_OPTS=%HBASE_OPTS% "-XX:+UseConcMarkSweepGC" "-Djava.net.preferIPv4Stack=true"
set HBASE_MASTER_OPTS=-Xmx512m
set HBASE_REGIONSERVER_OPTS=-Xmx512m
set HBASE_THRIFT_OPTS=-Xmx512m
set HBASE_ZOOKEEPER_OPTS=-Xmx256m
