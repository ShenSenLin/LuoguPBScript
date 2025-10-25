import requests
import json
import time
import os
import re
from typing import Dict, Any

class TokenTester:
    def __init__(self):
        self.base_url = "https://paintboard.luogu.me"
        self.get_token_url = f"{self.base_url}/api/auth/gettoken"
        self.uid = None
        self.access_key = None
        
    def load_config(self) -> bool:
        """加载配置文件"""
        try:
            if not os.path.exists('config.json'):
                print("❌ 未找到 config.json 文件")
                return False
                
            with open('config.json', 'r', encoding='utf-8') as f:
                config = json.load(f)
                
            self.uid = config.get('uid')
            if not self.uid:
                print("❌ config.json 中未找到 'uid' 字段")
                return False
                
            print(f"✅ 从 config.json 读取到 UID: {self.uid}")
            return True
            
        except json.JSONDecodeError as e:
            print(f"❌ config.json 格式错误: {e}")
            return False
        except Exception as e:
            print(f"❌ 读取配置文件失败: {e}")
            return False

    def load_access_key(self) -> bool:
        """加载AccessKey文件，处理BOM问题"""
        file_paths = ['accesskey.txt', 'token.txt']
        access_key = None
        
        for file_path in file_paths:
            try:
                if os.path.exists(file_path):
                    print(f"🔍 尝试读取文件: {file_path}")
                    
                    # 方法1: 使用utf-8-sig自动去除BOM
                    with open(file_path, 'r', encoding='utf-8-sig') as f:
                        content = f.read().strip()
                        
                    if content:
                        access_key = content
                        print(f"✅ 从 {file_path} 读取到 AccessKey (使用utf-8-sig)")
                        break
                        
            except Exception as e:
                print(f"⚠️  读取 {file_path} 失败: {e}")
                continue
                
        if not access_key:
            print("❌ 未在任何文件中找到有效的 AccessKey")
            return False
            
        # 清理AccessKey：去除所有不可见字符和BOM
        original_key = access_key
        self.access_key = access_key.strip()
        
        # 手动去除BOM字符（如果utf-8-sig没有完全处理）
        if self.access_key.startswith('\ufeff'):
            self.access_key = self.access_key[1:]
            
        # 去除所有空白字符
        self.access_key = ''.join(self.access_key.split())
        
        print(f"🔍 AccessKey 原始内容: {repr(original_key)}")
        print(f"🔍 AccessKey 清理后: {repr(self.access_key)}")
        print(f"🔍 AccessKey 长度: {len(self.access_key)}")
        
        # 检查是否还有BOM字符
        if any(ord(c) > 127 for c in self.access_key):
            print("⚠️  AccessKey 可能仍包含非ASCII字符")
            
        return True

    def test_connection(self) -> bool:
        """测试基础连接"""
        try:
            print("\n🔗 测试基础连接...")
            response = requests.get(self.base_url, timeout=10)
            print(f"✅ 基础连接正常 (状态码: {response.status_code})")
            return True
        except requests.exceptions.SSLError as e:
            print(f"❌ SSL证书错误: {e}")
            return False
        except requests.exceptions.ConnectionError as e:
            print(f"❌ 连接错误: {e}")
            return False
        except Exception as e:
            print(f"❌ 连接测试失败: {e}")
            return False

    def test_token_api(self) -> Dict[str, Any]:
        """测试Token API"""
        print("\n🔑 测试Token获取API...")
        
        # 准备请求数据
        data = {
            "uid": self.uid,
            "access_key": self.access_key
        }
        
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json",
            "Referer": f"{self.base_url}/",
            "Origin": self.base_url
        }
        
        print(f"📤 请求URL: {self.get_token_url}")
        print(f"📤 请求数据: {data}")
        
        result = {
            "success": False,
            "status_code": None,
            "response_headers": None,
            "response_body": None,
            "error": None,
            "token": None
        }
        
        try:
            print("\n🔄 发送请求...")
            response = requests.post(
                self.get_token_url,
                json=data,
                headers=headers,
                timeout=15,
                verify=True
            )
            
            result["status_code"] = response.status_code
            result["response_headers"] = dict(response.headers)
            
            print(f"📥 响应状态码: {response.status_code}")
            
            if response.status_code == 200:
                try:
                    response_data = response.json()
                    result["response_body"] = response_data
                    print(f"📥 响应体: {json.dumps(response_data, ensure_ascii=False, indent=2)}")
                    
                    if "data" in response_data:
                        data_content = response_data["data"]
                        if data_content.get("errorType"):
                            result["error"] = f"API错误: {data_content['errorType']}"
                            print(f"❌ {result['error']}")
                        else:
                            token = data_content.get("token")
                            if token:
                                result["success"] = True
                                result["token"] = token
                                print(f"✅ 成功获取Token: {token}")
                            else:
                                result["error"] = "响应中未找到token字段"
                                print(f"❌ {result['error']}")
                    else:
                        result["error"] = "响应中缺少data字段"
                        print(f"❌ {result['error']}")
                        
                except json.JSONDecodeError as e:
                    result["error"] = f"响应不是有效的JSON: {e}"
                    print(f"❌ {result['error']}")
                    print(f"📥 原始响应: {response.text}")
                    
            elif response.status_code == 403:
                result["error"] = "403 Forbidden - 访问被拒绝"
                print(f"❌ {result['error']}")
                print("💡 可能原因: UID和AccessKey不匹配，或AccessKey已过期")
                
            else:
                result["error"] = f"HTTP错误: {response.status_code}"
                print(f"❌ {result['error']}")
                print(f"📥 原始响应: {response.text}")
                
        except requests.exceptions.SSLError as e:
            result["error"] = f"SSL错误: {e}"
            print(f"❌ {result['error']}")
        except requests.exceptions.ConnectionError as e:
            result["error"] = f"连接错误: {e}"
            print(f"❌ {result['error']}")
        except requests.exceptions.Timeout as e:
            result["error"] = f"请求超时: {e}"
            print(f"❌ {result['error']}")
        except Exception as e:
            result["error"] = f"未知错误: {e}"
            print(f"❌ {result['error']}")
            
        return result

    def validate_token_format(self, token: str) -> bool:
        """验证Token格式"""
        print(f"\n🔍 验证Token格式: {token}")
        
        # UUID格式检查 (8-4-4-4-12)
        uuid_pattern = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', re.I)
        
        if uuid_pattern.match(token):
            print("✅ Token格式正确 (UUID格式)")
            return True
        else:
            print("⚠️  Token格式不符合标准UUID格式")
            return False

    def create_clean_accesskey_file(self):
        """创建干净的accesskey文件（去除BOM）"""
        try:
            original_files = ['accesskey.txt', 'token.txt']
            clean_content = None
            
            # 查找原始文件并读取内容
            for file_path in original_files:
                if os.path.exists(file_path):
                    with open(file_path, 'r', encoding='utf-8-sig') as f:
                        content = f.read().strip()
                    if content:
                        clean_content = content
                        print(f"🔍 从 {file_path} 读取到原始内容: {repr(content)}")
                        break
            
            if clean_content:
                # 创建干净的accesskey文件
                clean_file_path = 'accesskey_clean.txt'
                with open(clean_file_path, 'w', encoding='utf-8') as f:
                    f.write(clean_content)
                print(f"✅ 已创建干净的AccessKey文件: {clean_file_path}")
                print(f"✅ 干净内容: {repr(clean_content)}")
                return clean_file_path
            else:
                print("❌ 无法找到有效的AccessKey内容")
                return None
                
        except Exception as e:
            print(f"❌ 创建干净文件失败: {e}")
            return None

    def run_detailed_test(self):
        """运行详细测试"""
        print("=" * 60)
        print("🔧 Token获取测试工具 - BOM问题修复版")
        print("=" * 60)
        
        # 1. 加载配置
        if not self.load_config():
            return
        
        # 2. 加载AccessKey（使用BOM修复）
        if not self.load_access_key():
            print("\n🔄 尝试创建干净的AccessKey文件...")
            clean_file = self.create_clean_accesskey_file()
            if clean_file:
                # 重新加载
                self.access_key = None
                if not self.load_access_key():
                    return
            else:
                return
            
        # 3. 测试基础连接
        if not self.test_connection():
            print("⚠️  基础连接失败，但继续测试API...")
            
        # 4. 测试Token API
        result = self.test_token_api()
        
        # 5. 验证Token格式
        if result["success"] and result["token"]:
            self.validate_token_format(result["token"])
            
        # 6. 总结
        print("\n" + "=" * 60)
        print("📊 测试总结")
        print("=" * 60)
        
        if result["success"]:
            print("🎉 Token获取测试成功！")
            print(f"🔑 获取到的Token: {result['token']}")
            print("\n💡 下一步：在主脚本中使用这个Token进行绘画")
        else:
            print("❌ Token获取测试失败")
            if result["error"]:
                print(f"📝 错误信息: {result['error']}")
                
            print("\n🔧 故障排除建议:")
            print("1. 检查UID和AccessKey是否正确配对")
            print("2. 确认AccessKey没有过期") 
            print("3. 尝试手动在浏览器中访问API")
            print("4. 检查洛谷官方公告确认服务状态")

def main():
    """主函数"""
    tester = TokenTester()
    tester.run_detailed_test()

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⏹️  用户中断测试")
    except Exception as e:
        print(f"\n\n❌ 测试程序异常: {e}")