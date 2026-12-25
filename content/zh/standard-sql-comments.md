---
slug: standard-sql-comments
title: "标准SQL注释"
date: 2009-07-22
series: 数据库
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/4370266
  date: 2009-07-22
---
原来一直以为 C 语言风格的注释 `/* … */` 是标准 SQL 注释，今天查 SQL92 规范，才发现标准的注释是 `--`。当然，SQL92 这种注释只能注释一行，有其局限性。

顺便查了一下 SQL 标准的各种版本，如下：

### 1986 — SQL-86 / SQL-87

First formalized by ANSI.（由 ANSI 首次正式制定。）

### 1989 — SQL-89 / FIPS 127-1

Minor revision, adopted as [FIPS](http://en.wikipedia.org/wiki/Federal_Information_Processing_Standard) 127-1.（小修订，被采纳为 FIPS 127-1。）

### 1992 — SQL-92（SQL2，FIPS 127-2）

Major revision (ISO 9075), Entry Level [SQL-92](http://en.wikipedia.org/wiki/SQL-92) adopted as FIPS 127-2.（重大修订，即 ISO 9075，入门级 SQL-92 被采纳为 FIPS 127-2。）

### 1999 — [SQL:1999](http://en.wikipedia.org/wiki/SQL:1999)（SQL3）

Added regular expression matching, recursive queries, [triggers](http://en.wikipedia.org/wiki/Database_trigger), support for procedural and control-of-flow statements, non-scalar types, and some object-oriented features.（新增正则表达式匹配、递归查询、触发器、过程化与控制流语句支持、非标量类型以及一些面向对象特性。）

### 2003 — [SQL:2003](http://en.wikipedia.org/wiki/SQL:2003)

Introduced [XML](http://en.wikipedia.org/wiki/XML)-related features, window functions, standardized sequences, and columns with auto-generated values (including identity-columns).（引入 XML 相关特性、窗口函数、标准化序列，以及自动生成值的列（含标识列）。）

### 2006 — [SQL:2006](http://en.wikipedia.org/wiki/SQL:2006)

ISO/IEC 9075-14:2006 defines ways in which SQL can be used in conjunction with XML. It defines ways of importing and storing XML data in an SQL database, manipulating it within the database and publishing both XML and conventional SQL-data in XML form. In addition, it enables applications to integrate into their SQL code the use of [XQuery](http://en.wikipedia.org/wiki/XQuery), the XML Query Language published by the [W3C](http://en.wikipedia.org/wiki/W3C), to concurrently access ordinary SQL-data and XML documents.（定义了 SQL 与 XML 结合使用的方式：在 SQL 数据库中导入和存储 XML 数据、在数据库内操作，并以 XML 形式发布 XML 与常规 SQL 数据；还允许应用在 SQL 代码中使用 W3C 发布的 XML 查询语言 XQuery，同时访问普通 SQL 数据和 XML 文档。）

### 2008 — [SQL:2008](http://en.wikipedia.org/wiki/SQL:2008)

Legalizes ORDER BY outside cursor definitions. Adds INSTEAD OF triggers. Adds the TRUNCATE statement.（允许在游标定义之外使用 ORDER BY；新增 INSTEAD OF 触发器；新增 TRUNCATE 语句。）

(https://blog.csdn.net/DLite/article/details/4370266)
