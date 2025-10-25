import json
import time
import asyncio
import websockets
import struct
import uuid
import requests
from PIL import Image
from typing import Optional, List, Tuple, Dict
import ssl
import os
from dataclasses import dataclass
import aiohttp

@dataclass
class TokenInfo:
    """令牌信息"""
    access_key: str
    token: str
    uid: int

class FreshTokenPaintClient:
    """
    每次绘画都使用新Token的客户端
    """
    def __init__(self, base_url: str = "paintboard.luogu.me"):
        self.base_url = base_url
        self.ws_url = f"wss://{base_url}/api/paintboard/ws"
        self.get_token_url = f"https://{base_url}/api/auth/gettoken"
        self.get_board_url = f"https://{base_url}/api/paintboard/getboard"
        
        # 操作码定义
        self.OP_S2C_HEARTBEAT = 0xFC
        self.OP_S2C_PAINT_MSG = 0xFA
        self.OP_S2C_PAINT_RESULT = 0xFF
        self.OP_C2S_HEARTBEAT = 0xFB
        self.OP_C2S_PAINT = 0xFE
        
        self.paint_id = 0
        
    async def send_single_pixel_with_fresh_token(self, uid: int, access_key: str, x: int, y: int, r: int, g: int, b: int) -> str:
        """
        使用新Token发送单个像素绘画指令
        返回: "success", "cooldown", "invalid_token", "error", "timeout"
        """
        # 获取新Token
        token_info = self.get_fresh_token(uid, access_key)
        if not token_info:
            return "invalid_token"
        
        time.sleep(0.1)  # 确保Token生效

        # 建立WebSocket连接
        try:
            ws = await websockets.connect(
                self.ws_url, 
                ssl=ssl.create_default_context(),
                ping_interval=30,
                ping_timeout=10,
                close_timeout=10
            )
        except Exception as e:
            print(f"❌ WebSocket连接失败: {e}")
            return "error"
        
        # 生成绘画ID
        self.paint_id = (self.paint_id + 1) % 4294967296
        current_paint_id = self.paint_id
        
        response_received = asyncio.Event()
        response_status = None
        
        async def handle_messages():
            nonlocal response_status
            try:
                async for message in ws:
                    if isinstance(message, bytes):
                        status = await self._parse_message(message, current_paint_id)
                        if status is not None:
                            response_status = status
                            response_received.set()
                            break
            except Exception as e:
                print(f"处理消息异常: {e}")
        
        # 启动消息处理任务
        message_task = asyncio.create_task(handle_messages())
        
        try:
            # 构建数据包
            packet = bytearray()
            packet.append(self.OP_C2S_PAINT)
            packet.extend(struct.pack("<H", x))  # x坐标
            packet.extend(struct.pack("<H", y))  # y坐标  
            packet.extend([r, g, b])  # 颜色
            
            # UID (3字节)
            uid_bytes = struct.pack("<I", uid)
            packet.extend(uid_bytes[:3])
            
            # Token (16字节)
            packet.extend(uuid.UUID(token_info.token).bytes)
            
            # 绘画ID
            packet.extend(struct.pack("<I", current_paint_id))
            
            # 发送数据
            await ws.send(packet)
            print(f"🎨 发送像素: ({x},{y}) RGB({r},{g},{b}) ID:{current_paint_id}")
            
            # 等待响应（最多5秒）
            try:
                await asyncio.wait_for(response_received.wait(), timeout=5.0)
                
                if response_status == 0xEF:  # 成功
                    return "success"
                elif response_status == 0xEE:  # 冷却中
                    return "cooldown"
                elif response_status == 0xED:  # Token无效
                    return "invalid_token"
                else:  # 其他错误
                    return "error"
                    
            except asyncio.TimeoutError:
                print("⏰ 等待响应超时")
                return "timeout"
            
        except Exception as e:
            print(f"❌ 发送像素失败: {e}")
            return "error"
        finally:
            # 清理资源
            message_task.cancel()
            await ws.close()
    
    async def _parse_message(self, data: bytes, expected_paint_id: int) -> Optional[int]:
        """解析二进制消息，返回状态码"""
        offset = 0
        total_len = len(data)
        
        while offset < total_len:
            op = data[offset]
            offset += 1
            
            if op == self.OP_S2C_HEARTBEAT:
                # 心跳响应
                continue
            
            elif op == self.OP_S2C_PAINT_RESULT:
                # 绘画结果
                if offset + 5 <= total_len:
                    paint_id = struct.unpack("<I", data[offset:offset+4])[0]
                    status = data[offset+4]
                    offset += 5
                    
                    status_msgs = {
                        0xEF: "成功",
                        0xEE: "冷却中", 
                        0xED: "Token无效",
                        0xEC: "请求格式错误",
                        0xEB: "无权限",
                        0xEA: "服务器错误"
                    }
                    
                    msg = status_msgs.get(status, f"未知状态{status}")
                    print(f"🎯 绘画结果 [ID:{paint_id}]: {msg}")
                    
                    # 检查响应ID是否匹配
                    if paint_id == expected_paint_id:
                        return status
                
                continue
            
            elif op == self.OP_S2C_PAINT_MSG:
                # 他人绘画消息，跳过
                if offset + 6 <= total_len:
                    offset += 7
                continue
            
            else:
                print(f"未知操作码: {op}")
                break
        
        return None
    
    async def get_board_state(self) -> Optional[Dict[Tuple[int, int], Tuple[int, int, int]]]:
        """获取当前画板状态"""
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(self.get_board_url, timeout=30) as response:
                    if response.status == 200:
                        board_data = await response.read()
                        return self._parse_board_data(board_data)
                    else:
                        print(f"❌ 获取画板失败: {response.status}")
                        return None
        except Exception as e:
            print(f"❌ 获取画板异常: {e}")
            return None
    
    def _parse_board_data(self, board_data: bytes) -> Dict[Tuple[int, int], Tuple[int, int, int]]:
        """解析画板数据"""
        pixels = {}
        width, height = 1000, 600
        
        for y in range(height):
            for x in range(width):
                index = (y * width + x) * 3
                if index + 2 < len(board_data):
                    r = board_data[index]
                    g = board_data[index + 1] 
                    b = board_data[index + 2]
                    pixels[(x, y)] = (r, g, b)
        
        return pixels
    
    def get_fresh_token(self, uid: int, access_key: str) -> Optional[TokenInfo]:
        """获取全新的绘画Token"""
        try:
            print(f"🔄 获取新Token: UID={uid}")
            
            response = requests.post(
                self.get_token_url,
                json={"uid": uid, "access_key": access_key},
                headers={"Content-Type": "application/json"},
                timeout=10
            )
            
            if response.status_code == 200:
                result = response.json()
                if "data" in result:
                    data = result["data"]
                    if data.get("errorType"):
                        print(f"❌ 获取Token失败: {data['errorType']}")
                        return None
                    
                    token = data.get("token")
                    if token:
                        print(f"✅ 获取Token成功: {token[:8]}...")
                        return TokenInfo(access_key=access_key, token=token, uid=uid)
            
            print("❌ 获取Token响应格式错误")
            return None
            
        except Exception as e:
            print(f"❌ 获取Token异常: {e}")
            return None

class FreshTokenPaintMaintainer:
    """
    每次绘画都使用新Token的绘板维护器
    """
    def __init__(self):
        self.config = self.load_config()
        self.client = FreshTokenPaintClient()
        self.target_pixels = []  # 目标像素列表
        self.current_pixels = {}  # 当前画板状态
        self.running = False
        
        # 统计
        self.iteration_count = 0
        self.success_count = 0
        self.failed_count = 0
        
    def load_config(self) -> dict:
        """加载配置"""
        try:
            with open('config.json', 'r', encoding='utf-8') as f:
                config = json.load(f)
                print("✅ 配置文件加载成功")
                return config
        except Exception as e:
            print(f"❌ 加载配置文件失败: {e}")
            return {
                "image_path": "logo.png",
                "output_width": 50,
                "output_height": 50, 
                "start_x": 282,
                "start_y": 549,
                "uids": [566665],
                "maintenance_interval": 3,
                "ignore_white": True
            }
    
    def load_access_keys(self) -> List[str]:
        """加载AccessKey"""
        try:
            with open('accesskey.txt', 'r', encoding='utf-8-sig') as f:
                lines = f.readlines()
            
            keys = []
            for line in lines:
                key = line.strip()
                # 清理BOM和空白
                key = ''.join(key.split())
                if key.startswith('\ufeff'):
                    key = key[1:]
                if key:
                    keys.append(key)
                    print(f"✅ 加载AccessKey: {key}")
            
            return keys
        except Exception as e:
            print(f"❌ 加载AccessKey失败: {e}")
            return []
    
    def prepare_image(self) -> bool:
        """准备目标图像"""
        try:
            image_path = self.config.get('image_path', 'logo.png')
            output_width = self.config.get('output_width', 50)
            output_height = self.config.get('output_height', 50)
            start_x = self.config.get('start_x', 0)
            start_y = self.config.get('start_y', 0)
            ignore_white = self.config.get('ignore_white', True)
            
            if not os.path.exists(image_path):
                print(f"❌ 图像文件不存在: {image_path}")
                return False
            
            # 打开并调整图像
            image = Image.open(image_path).convert('RGB')
            
            # 计算缩放比例
            width_ratio = output_width / image.width
            height_ratio = output_height / image.height
            scale_ratio = min(width_ratio, height_ratio)
            new_width = int(image.width * scale_ratio)
            new_height = int(image.height * scale_ratio)
            
            resized_image = image.resize((new_width, new_height), Image.LANCZOS)
            
            # 计算居中偏移
            offset_x = start_x + (output_width - new_width) // 2
            offset_y = start_y + (output_height - new_height) // 2
            
            print(f"📍 绘制位置: ({offset_x}, {offset_y})")
            print(f"📏 图像尺寸: {new_width} x {new_height}")
            
            # 提取像素
            self.target_pixels.clear()
            for y in range(new_height):
                for x in range(new_width):
                    r, g, b = resized_image.getpixel((x, y))
                    if ignore_white and (r, g, b) == (255, 255, 255):
                        continue
                    self.target_pixels.append((offset_x + x, offset_y + y, r, g, b))
            
            print(f"✅ 准备图像完成: {len(self.target_pixels)} 个像素")
            return True
            
        except Exception as e:
            print(f"❌ 准备图像失败: {e}")
            return False
    
    async def sync_board_state(self):
        """同步画板状态"""
        print("🔄 同步画板状态...")
        pixels = await self.client.get_board_state()
        if pixels:
            self.current_pixels = pixels
            print(f"✅ 画板状态同步完成")
        else:
            print("❌ 画板状态同步失败")
    
    def get_next_pixel(self) -> Optional[Tuple[int, int, int, int, int]]:
        """获取下一个需要修复的像素"""
        for x, y, r, g, b in self.target_pixels:
            current_color = self.current_pixels.get((x, y))
            if current_color is None or current_color != (r, g, b):
                return (x, y, r, g, b)
        return None
    
    async def run(self):
        """运行主程序"""
        print("🚀 启动新Token绘板维护系统")
        
        # 加载AccessKey
        access_keys = self.load_access_keys()
        if not access_keys:
            return
        
        # 获取UID列表
        uids = self.config.get('uids', [])
        if not uids:
            print("❌ 配置中未找到UID")
            return
        
        if len(access_keys) != len(uids):
            print("❌ AccessKey数量与UID数量不匹配")
            return
        
        # 准备图像
        if not self.prepare_image():
            return
        
        # 初始同步画板状态
        await self.sync_board_state()
        
        # 主循环
        self.running = True
        
        try:
            while self.running:
                self.iteration_count += 1
                print(f"\n--- 迭代 #{self.iteration_count} ---")
                
                # 定期同步画板状态 (每5次迭代)
                if self.iteration_count % 20 == 0:
                    await self.sync_board_state()
                
                # 获取下一个需要修复的像素
                pixel = self.get_next_pixel()
                if not pixel:
                    print("✅ 所有像素都已正确，等待变化...")
                    await asyncio.sleep(self.config.get('maintenance_interval', 3))
                    continue
                
                x, y, r, g, b = pixel
                
                # 使用第一个UID和AccessKey
                current_uid = uids[0]
                current_access_key = access_keys[0]
                
                print(f"🎯 修复像素: ({x},{y}) -> RGB({r},{g},{b})")
                
                # 发送单个像素（每次都会获取新Token）
                result = await self.client.send_single_pixel_with_fresh_token(
                    current_uid, current_access_key, x, y, r, g, b
                )
                
                # 根据实际响应结果更新状态
                if result == "success":
                    # 只有在服务器确认成功时才更新本地状态
                    self.current_pixels[(x, y)] = (r, g, b)
                    self.success_count += 1
                    print(f"✅ 像素修复成功")
                    
                elif result == "cooldown":
                    print(f"⏳ 服务器冷却中，等待10秒...")
                    self.failed_count += 1
                    await asyncio.sleep(10)  # 冷却时等待10秒
                    
                elif result == "invalid_token":
                    print(f"❌ Token无效，等待1秒后继续...")
                    self.failed_count += 1
                    await asyncio.sleep(1)
                    
                elif result in ["error", "timeout"]:
                    print(f"❌ 发送失败: {result}，等待0.1秒...")
                    self.failed_count += 1
                    await asyncio.sleep(0.1)
                
                # 显示统计
                total_pixels = len(self.target_pixels)
                correct_pixels = sum(1 for px in self.target_pixels 
                                   if self.current_pixels.get((px[0], px[1])) == (px[2], px[3], px[4]))
                progress = f"{correct_pixels}/{total_pixels}"
                success_rate = self.success_count / (self.success_count + self.failed_count) * 100 if (self.success_count + self.failed_count) > 0 else 0
                
                print(f"📊 统计: 成功={self.success_count}, 失败={self.failed_count}, 进度={progress}, 成功率={success_rate:.1f}%")
                
                # 等待间隔
                interval = self.config.get('maintenance_interval', 3)
                await asyncio.sleep(interval)
                
        except KeyboardInterrupt:
            print("\n🛑 用户中断程序")
        except Exception as e:
            print(f"❌ 程序异常: {e}")
        finally:
            self.running = False
            print("✅ 程序退出完成")

async def main():
    maintainer = FreshTokenPaintMaintainer()
    await maintainer.run()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n🛑 程序被用户中断")