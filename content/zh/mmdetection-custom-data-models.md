---
slug: mmdetection-custom-data-models
title: "不修改MMDetection源码使用自定义数据和模型"
date: 2023-06-19
series: 人工智能
lang: zh
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/131292855
  date: 2023-06-19
---
刚开始用 MMDetection 框架，希望使用自己的模型和训练数据集，因此粗略看了官方教程和网上的一些资料。然而，这些资料大多数都需要修改 MMDetection 安装目录下的文件，这显然不是一种很好的做法。下面以目标检测为例，我通过自己摸索，总结了一种非侵入式的模型和 MMDetection 数据配置方法。

## 1、安装和配置 MMDetection

通过源码安装 MMDetection，具体安装方式参考官网 GET STARTED — MMDetection 3.0.0 documentation。

为方便在项目中引用，我们创建一个软链接，将 mmdetection 的根目录映射为当前项目工作目录下的一个子目录，假设为 "mm/mmdetection/"。这里安装的是 mmdet 3.0.0 版本。

## 2、准备自定义数据集

官方推荐 COCO 数据集，但我发现 COCO 的描述文件将不同的图片耦合到了一起，且当图片比较多的时候，这个文件很大，不利于调试和修改。因此我改用 VOC 格式，每个图片使用一个描述文件。假设数据目录为 "data"。

假设目标有 7 种类型：`Car`、`Bus`、`Truck`、`Motor`、`Bike`、`Rider`、`Person`。

本地项目的目录结构如下：

```text
├─data
│  ├─readme.txt
│  └─VOC2007
│     ├─Annotations
│     ├─ImageSets
│     │  └─Main
│     └─JPEGImages
├─mm
│  ├─config
│  ├─mmdetection
│  └─models
```

## 3、创建数据集配置文件 mm/config/da_dataset.py

```python
_base_ = ['../mmdetection/configs/_base_/datasets/voc0712.py']

batch_size = 8
num_workers = 4
data_root = 'data/'
imageset_dir = 'VOC2007/ImageSets/Main/'

metainfo = {
    'classes': ('Car', 'Bus', 'Truck', 'Motor', 'Bike', 'Rider', 'Person'),
    'palette': [(106, 0, 228), (119, 11, 32), (165, 42, 42), (0, 0, 192),
                (197, 226, 255), (0, 60, 100), (0, 0, 142)]
}

backend_args = None

train_pipeline = [
    dict(type='LoadImageFromFile', backend_args=backend_args),
    dict(type='LoadAnnotations', with_bbox=True),
    dict(type='Resize', scale=(1000, 600), keep_ratio=True),
    dict(type='RandomFlip', prob=0.5),
    dict(type='PackDetInputs')
]

test_pipeline = [
    dict(type='LoadImageFromFile', backend_args=backend_args),
    dict(type='Resize', scale=(1000, 600), keep_ratio=True),
    # avoid bboxes being resized
    dict(type='LoadAnnotations', with_bbox=True),
    dict(
        type='PackDetInputs',
        meta_keys=('img_id', 'img_path', 'ori_shape', 'img_shape',
                   'scale_factor'))
]

train_dataloader = dict(
    batch_size=batch_size,
    num_workers=num_workers,
    persistent_workers=True,
    sampler=dict(type='DefaultSampler', shuffle=True),
    batch_sampler=dict(type='AspectRatioBatchSampler'),
    dataset=dict(
        _delete_=True,
        type={{_base_.dataset_type}},
        metainfo=metainfo,
        data_root=data_root,
        ann_file=imageset_dir + 'train.txt',
        #data_prefix=dict(img=data_root + 'VOC2007/'),
        data_prefix=dict(sub_data_root='VOC2007/'),
        filter_cfg=dict(
            filter_empty_gt=True, min_size=32, bbox_min_size=32),
        pipeline=train_pipeline,
        backend_args=backend_args
    )
)

val_dataloader = dict(
    batch_size=batch_size,
    num_workers=num_workers,
    persistent_workers=True,
    drop_last=False,
    sampler=dict(type='DefaultSampler', shuffle=False),
    dataset=dict(
        data_root=data_root,
        test_mode=True,
        metainfo=metainfo,
        ann_file=imageset_dir + 'val.txt',
        #data_prefix=dict(img=data_root + 'VOC2007/'),
        data_prefix=dict(sub_data_root='VOC2007/'),
        pipeline=test_pipeline
   )
)

test_dataloader = dict(
    batch_size=batch_size,
    num_workers=num_workers,
    persistent_workers=True,
    drop_last=False,
    sampler=dict(type='DefaultSampler', shuffle=False),
    dataset=dict(
        data_root=data_root,
        test_mode=True,
        metainfo=metainfo,
        ann_file=imageset_dir + 'test.txt',
        data_prefix=dict(img=data_root + 'VOC2007/'),
        pipeline=test_pipeline
   )
)

# Pascal VOC2007 uses `11points` as default evaluate mode, while PASCAL
# VOC2012 defaults to use 'area'.
val_evaluator = dict(type='VOCMetric', metric='mAP', eval_mode='11points')

test_evaluator = val_evaluator
```

## 4、创建自定义模型类

创建一个 Faster-RCNN 的子类，放在 mm/models/env_models.py 中，代码如下：

```python
from mmdet.registry import MODELS
from mmdet.utils import ConfigType, OptConfigType, OptMultiConfig
from mmdet.models.detectors.faster_rcnn import FasterRCNN

@MODELS.register_module()
class EnvFaterRCNN(FasterRCNN):
    def __init__(self,
                 backbone: ConfigType,
                 rpn_head: ConfigType,
                 roi_head: ConfigType,
                 train_cfg: ConfigType,
                 test_cfg: ConfigType,
                 neck: OptConfigType = None,
                 data_preprocessor: OptConfigType = None,
                 init_cfg: OptMultiConfig = None) -> None:
        super().__init__(
            backbone=backbone,
            neck=neck,
            rpn_head=rpn_head,
            roi_head=roi_head,
            train_cfg=train_cfg,
            test_cfg=test_cfg,
            init_cfg=init_cfg,
            data_preprocessor=data_preprocessor)
```

## 5、创建基础运行配置文件 mm/config/da_base.py

```python
_base_ = [
    'da_dataset.py',
    '../mmdetection/configs/_base_/schedules/schedule_1x.py',  # 训练策略
    '../mmdetection/configs/_base_/default_runtime.py'         # 默认运行设置
]

checkpoint_config = dict(interval=10)

log_config = dict(
    interval=100
)
```

## 6、创建特定模型相关的配置文件 mm/config/da_faster-rcnn.py

```python
_base_ = [
    '../mmdetection/configs/_base_/models/faster-rcnn_r50_fpn.py',
    'da_base.py'            # 默认运行设置
]

custom_imports = dict(
    imports=['env_models'],
    #imports=['mmdet.models.detectors.env_models'],
    allow_failed_imports=False
)

model = dict(
    type="EnvFaterRCNN",
    roi_head=dict(
        # head 中的 num_classes 以匹配数据集中的类别数
        bbox_head=dict(num_classes=7)
    )
)

max_epochs = 100

train_cfg = dict(type='EpochBasedTrainLoop', max_epochs=max_epochs, val_interval=1)

param_scheduler = [
    dict(
        type='LinearLR', start_factor=0.001, by_epoch=False, begin=0, end=500),
    dict(
        type='MultiStepLR',
        begin=0,
        end=max_epochs,
        by_epoch=True,
        milestones=[8, 11, 50, 70, 90, 99],
        gamma=0.1)
]
```

## 7、训练

在安装了 Python 的命令行环境下执行：

```bash
set PYTHONPATH=./mm/models
python mm/mmdetection/tools/train.py mm/config/da_faster-rcnn.py
```

上面第一行把自定义模型源码目录加入到 Python 运行环境中；第二行执行真正的训练过程。

至此，已经全部配置完成。注意，我们并没有改动 MMDetection 的任何源码或目录。

## 8、解决问题

MMDetection 的 VOC 评估数据类别显示不对，有 bug，顺手改了，位于 mmdetection/mmdet/evaluation/metrics/voc_metric.py 第 127 行。改为如下形式：

```python
            if dataset_type in ['VOC2007', 'VOC2012']:
#                dataset_name = 'voc'
                dataset_name = self.dataset_meta['classes']
```

(https://blog.csdn.net/DLite/article/details/131292855)
