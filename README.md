12月15号 同步移植了[https://github.com/83066/openpilot-opc4-archive](https://github.com/83066/openpilot-opc4-archive) 关于大模型相关的功能

1、USB 连接角色、设备拓扑检测增强	已移植
2、USB 2.0 降速识别	已移植
3、ASM2464PD USB 3.0 软复位	已移植
4、F3 PCIe 断电及上电控制	已移植
5、PCIe LTSSM 状态确认、Power ACK	已移植
6、停车后 GPU 故障恢复	已移植
7、GPU 使用进程检查及安全等待	已移植
8、Chestnut 重新识别后的 UI 状态刷新	已移植
9、Chestnut 停车后安全断电管理	已移植


10、移植  高速盲区避让，在60km以上，会监测盲区来车做横向偏移调整
11、移植  视觉雷达侧向避障
12、移植  切入车辆预减速
13、移植  前车短暂丢失预减速
14、移植  自动驾驶性格切换
15、移植  自动变道平顺控制
16、移植  Tesla 原厂 FCW 辅助
