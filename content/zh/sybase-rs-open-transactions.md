---
slug: sybase-rs-open-transactions
title: "查看Sybase RS队列开放事务的方法"
date: 2008-03-31
series: 数据库
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/4039123
  date: 2008-03-31
---
Sybase RS队列阻塞，导致复制数据无法正常传输，常常是由于开放事务（未完成的事务）造成的。排查方法如下：

1. admin who, sqt
   在 First Trans中如果显示类似于下面的内容，表示此队列有开放事务：
   ```
   st:O,cmds:1,qid:8286:41:42
   ```
   st:0表示出站队列，cmds:1表示有一个开放事务，qid:8286:41:42表示段号为8286, 块号为41， 行号为42

2. 查看开放事务内容和来源：
   ```
   sysadmin sqt_dump_queue, q_number, q_type, reader [, open]
   ```
   例如：
   ```
   sysadmin sqt_dump_queue, 50029, 0, 0,open
   ```
   在RS日志中输出。形如：
   ```
   I. 2007/03/08 18:44:57. TRANSACTION CACHE for 50029:0
   I. 2007/03/08 18:44:57.    TRAN_OPEN TID=  '00000000001c8cb60014' DSFY724K_ZS Orign=50077. 1 commands. in memory
   I. 2007/03/08 18:44:57.         Tran Name '_upd' User:'FY2000Login'
   I. 2007/03/08 18:44:57.         LQID 8286:41:42    begin transaction
   I. 2007/03/08 18:44:57. END TRANSACTION CACHE for 50029:0
   ```

3. 查看稳定队列内容
   语法：
   ```
   sysadmin dump_queue, q_number, q_type, seg, blk, cnt [, RSSD | client]
   ```
   例如，看上面的出站队列50029:0, 8286:41:42
   ```
   sysadmin dump_queue, 50029, 0, 8286, 41, 10, client
   ```

4. 删除稳定队列中的单个消息
   ```
   sysadmin sqm_zap_command, q_number, q_type,seg, blk, row
   ```

参数说明：

- **q_number, q_type**：标识包含要删除的消息的稳定队列。使用 admin who、admin who, sqm 和 admin who, sqt 可以查找这些值。
- **seg**：标识稳定队列中的段。
- **blk**：标识段中的 16K 块。块的编号是从 1 到 64。
- **row**：块中要删除的命令所在的行号。

示例：
```
sysadmin sqm_zap_command, 103, 1, 15, 65, 2
```

(https://blog.csdn.net/DLite/article/details/4039123)
