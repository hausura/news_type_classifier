import requests
from urllib.parse import urlparse
from bs4 import BeautifulSoup, NavigableString, Tag
from pymongo import MongoClient
from typing import List, Dict, Optional
import concurrent.futures

# --- Cấu hình MongoDB ---
MONGO_URI = "mongodb://admin:admin@localhost:27017/"
DATABASE_NAME = "crawler" 

MUST_HAVE_CONDITION = "<audio"
news_type = "podcast"
COLLECTION_NAME = "news_"+ news_type
MAX_WORKERS = 10 

def read_urls_from_file(file_path: str) -> List[str]:
    urls = []
    try:
        with open(file_path, 'r') as f:
            for line in f:
                url = line.strip()
                if url:
                    urls.append(url)
    except FileNotFoundError:
        print(f"Lỗi: Không tìm thấy file tại đường dẫn: {file_path}")
    return urls

PROXY_HOST = "172.16.2.202:3128" 
PROXY_USERNAME = "namnh122"
PROXY_PASSWORD = "Vai@2025"
PROXY_AUTH_URL = f"http://{PROXY_USERNAME}:{PROXY_PASSWORD}@{PROXY_HOST}"

PROXIES = {    "http": PROXY_AUTH_URL,
    "https": PROXY_AUTH_URL,
}

def fetch_html(url: str, timeout: int = 10) -> Optional[str]:
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }
        response = requests.get(url, headers=headers, timeout=timeout, verify=False)
        response.raise_for_status() 
        response.encoding = response.apparent_encoding 
        return response.text
    
    except requests.exceptions.RequestException as e:
        print(f"Lỗi khi fetch URL {url}: {e}")
        return None


from bs4 import BeautifulSoup, Tag

def clean_html(html_content: str) -> str:
    soup = BeautifulSoup(html_content, 'html.parser')

    #Xóa các thẻ không cần thiết
    for tag in soup(['script', 'style', 'footer', 'noscript','textarea', 'ul','li','link','i','meta']): #, '',])
        tag.decompose()



    #Xử lý thẻ có href
    for tag in soup.find_all(href=True):
        # Kiểm tra an toàn tuyệt đối
        if not isinstance(tag, Tag):
            continue
        if not hasattr(tag, 'attrs') or not isinstance(tag.attrs, dict):
            continue
        if 'href' not in tag.attrs:
            continue
        href = tag.get('href')
        if not href or not isinstance(href, str):
            continue
        href = href.strip().lower()
        if href.startswith('/') or 'javascript' or 'http' in href:
            tag.decompose()
            # else:
            #     tag.decompose()
    keywords = ['footer', 'hotline', 'comment', 'share','breadcrumb','banner','feedback','list']
    # Xóa các tag theo keyword
    tags_to_remove = soup.find_all(lambda tag: 
        isinstance(tag, Tag) and 
        any(
            keyword in (tag.get('id') or '').lower() or 
            any(keyword in c.lower() for c in tag.get('class', []))
            for keyword in keywords
        )
    )
    for tag in tags_to_remove:
        if tag.parent:
            tag.decompose()
    # Danh sách các đuôi file media
    media_extensions = {
        'audio': ['.mp3'],
        'video': ['.mp4', '.webm', '.ogg', '.mov', '.avi'],
        'image': ['.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg'], # Đã bổ sung
    }

    # Tìm tất cả các thẻ có khả năng chứa URL media
    for tag in soup.find_all(['a', 'source', 'embed', 'div', 'p', 'span']):
        
        url_attribute = None
        media_type = None 

        for attr_name in ['href', 'src', 'data-src']:
            url_value = tag.get(attr_name, '')
            if not url_value:
                continue
            
            url_lower = url_value.lower()
            
            if any(url_lower.endswith(ext) for ext in media_extensions['audio']):
                url_attribute = url_value
                media_type = 'audio'
                break
            
            if any(url_lower.endswith(ext) for ext in media_extensions['video']):
                url_attribute = url_value
                media_type = 'video'
                break
            
            if any(url_lower.endswith(ext) for ext in media_extensions['image']):
                url_attribute = url_value
                media_type = 'image'
                break

        if url_attribute and tag.parent:
            new_tag = None
            
            if media_type == 'audio':
                # Tạo thẻ <audio>
                new_tag = soup.new_tag("audio", controls="controls", src=url_attribute)
                
            elif media_type == 'video':
                # Tạo thẻ <video>
                new_tag = soup.new_tag("video", controls="controls", src=url_attribute)
                
            elif media_type == 'image':
                # TẠO THẺ <img> 🖼️
                # Thẻ <img> thường chỉ cần src. Thêm 'alt' (văn bản thay thế) là tốt.
                # Có thể giữ lại class nếu có (tùy thuộc vào yêu cầu CSS)
                new_tag = soup.new_tag("img", src=url_attribute)
                # Để giữ lại class cho CSS styling, bạn có thể làm:
                # new_tag = soup.new_tag("img", src=url_attribute, alt="Image content")
                # if 'class' in tag.attrs:
                #     new_tag['class'] = tag.attrs['class']

            if new_tag:
                tag.replace_with(new_tag)
    # Xóa text trôi nổi (text không nằm trong thẻ <p>, <div>, <li>, v.v.)
    allowed_parents = {'p', 'li', 'section', 'article', 'blockquote','h1','h2','strong'}
    for text_node in soup.find_all(string=True):
        if isinstance(text_node, NavigableString):
            parent = text_node.parent
            # Nếu text không nằm trong thẻ hợp lệ và không phải là khoảng trắng
            if parent.name not in allowed_parents and text_node.strip():
                text_node.extract()

    # Lấy nội dung body sau khi làm sạch
    body_tag = soup.find('body')
    if body_tag:
        cleaned_html_string = ''.join(str(child) for child in body_tag.contents)
    else:
        cleaned_html_string = str(soup)

    # 6️⃣ Làm sạch khoảng trắng
    cleaned_html_string = re.sub(r'[\r\n\t]+', ' ', cleaned_html_string)
    cleaned_html_string = re.sub(r'>\s+<', '><', cleaned_html_string)
    cleaned_html_string = re.sub(r'\s{2,}', ' ', cleaned_html_string).strip()

    return cleaned_html_string

    
def extract_domain(url: str) -> str:
    try:
        netloc = urlparse(url).netloc
        # Loại bỏ cổng (port) nếu có
        return netloc.split(':')[0]
    except:
        return ""

# ----------------------------------------------------------------------
def process_single_url(url: str):
    """
    Hàm Worker để xử lý fetch, clean và save cho một URL duy nhất.
    Sẽ được gọi bởi ThreadPoolExecutor.
    """
    print(f"--- Bắt đầu xử lý URL: {url} ---")
    
    # 1. Fetch HTML
    html_content = fetch_html(url)
    # if not html_content:
        # print(f"Bỏ qua: Không thể fetch HTML từ {url}")
        # return
        
    # 2. Clean HTML
    cleaned_html = clean_html(html_content)
    if(MUST_HAVE_CONDITION not in cleaned_html):
        print()
        print(f"cleaned_html: {url}")
        return
    # 3. Extract Domain
    domain = extract_domain(url)
    
    # 4. Chuẩn bị dữ liệu để lưu
    data = {
        "url": url,
        "domain": domain,
        "html": cleaned_html,
    }
    
    # 5. Lưu vào MongoDB
    save_to_mongo(data, MONGO_URI, DATABASE_NAME, COLLECTION_NAME)
    
def save_to_mongo(data_record: Dict, mongo_uri: str, db_name: str, collection_name: str) -> bool:
    try:
        # Thiết lập kết nối
        client = MongoClient(mongo_uri)
        db = client[db_name]
        collection = db[collection_name]
        
        # Thực hiện insert
        collection.insert_one(data_record)
        print(f"✅ Đã lưu dữ liệu của URL: {data_record.get('url')} vào MongoDB.")
        
        # Đóng kết nối
        client.close()
        return True
    except Exception as e:
        print(f"❌ Lỗi khi lưu vào MongoDB: {e}")
        return False

def process_and_save_urls_multithreaded(urls_file_path: str):
    urls_list = read_urls_from_file(urls_file_path)
    
    if not urls_list:
        print("Không có URL nào để xử lý. Vui lòng kiểm tra file đầu vào.")
        return

    print(f"Tìm thấy {len(urls_list)} URL để xử lý.")
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        executor.map(process_single_url, urls_list)
        
    print("\nTất cả các luồng đã hoàn thành công việc.")
    
    
def process_and_save_urls(urls_file_path: str):
    """
    Thực hiện toàn bộ quy trình: đọc URLs -> fetch -> clean -> save.
    """
    urls_list = read_urls_from_file(urls_file_path)
    
    if not urls_list:
        print("Không có URL nào để xử lý. Vui lòng kiểm tra file đầu vào.")
        return

    print(f"Tìm thấy {len(urls_list)} URL để xử lý.")
    
    for url in urls_list:
        print(f"\n--- Xử lý URL: {url} ---")
        
        # 1. Fetch HTML
        html_content = fetch_html(url)
        if not html_content:
            continue
            
        # 2. Clean HTML (Loại script và \n)
        cleaned_html = clean_html(html_content)
        
        # 3. Extract Domain
        domain = extract_domain(url)
        
        # 4. Chuẩn bị dữ liệu để lưu
        data = {
            "url": url,
            "domain": domain,
            "html": cleaned_html, # Chuỗi HTML không có \n
            "crawled_at": datetime.datetime.now()
        }
        
        # 5. Lưu vào MongoDB
        save_to_mongo(data, MONGO_URI, DATABASE_NAME, COLLECTION_NAME)

# ----------------------------------------------------------------------


import trafilatura
import json
from typing import Dict, Optional
from bs4 import BeautifulSoup

import trafilatura
# ... (các imports khác)

def extract_clean_html( html_content: str) -> Optional[Dict]:
    """
    Sử dụng Trafilatura để trích xuất HTML sạch của nội dung chính và metadata.
    """
    
    # 1. Trích xuất HTML nội dung chính
    main_html = trafilatura.extract(
        html_content,
        output_format='html'
    )
    
    if not main_html:
        print(f"Không thể trích xuất HTML nội dung chính từ URL: {url}")
        return None
    
    # 2. Trích xuất Metadata (Sẽ trả về đối tượng Document)
    metadata_object = trafilatura.extract_metadata(html_content)
    
    # 🚨 ĐIỂM SỬA LỖI QUAN TRỌNG 🚨
    # Chuyển đổi đối tượng metadata thành dictionary nếu nó tồn tại
    if metadata_object:
        # Sử dụng phương thức .as_dict() của đối tượng Document để chuyển đổi
        metadata = metadata_object.as_dict()
    else:
        metadata = {}

    # 3. Làm sạch cuối cùng
    cleaned_main_html = " ".join(main_html.split())
    
    return {
        # Bây giờ, 'metadata' là một dictionary hợp lệ và có thể dùng .get()
        "title": metadata.get("title", ""),
        "author": metadata.get("author", ""),
        "publish_time": metadata.get("date", ""), # Trafilatura thường dùng key 'date'
        "content_html_clean": cleaned_main_html,
    }
# Các hàm khác (process_single_url, fetch_html, etc.) giữ nguyên.
import re
from bs4 import BeautifulSoup, Tag
from typing import Set

# Danh sách các thẻ thường chứa nội dung không chính





# --- Ví dụ sử dụng ---
if __name__ == '__main__':
    # # # import datetime
    
    print("BẮT ĐẦU QUY TRÌNH CRAWL VÀ LƯU VÀO MONGO")
    process_and_save_urls_multithreaded("./data/news_"+news_type+"_urls.txt")
    print("\nHOÀN THÀNH.")
    
    # # Test clean html
    # url = "https://vietnam.travel/vietnamnow"
    # html = fetch_html(url)
    # clean_data =  clean_html(html)
    
    
    # print(clean_data)
    # print(html[0:20000])