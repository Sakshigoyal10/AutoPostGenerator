import requests
from urllib.parse import urlencode
from datetime import datetime

class LinkedInAPI:
    AUTH_URL = "https://www.linkedin.com/oauth/v2/authorization"
    TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
    API_BASE = "https://api.linkedin.com/v2"
    
    def __init__(self, client_id, client_secret, redirect_uri):
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        
    def get_authorization_url(self, state=None):
        params = {
            'response_type': 'code',
            'client_id': self.client_id,
            'redirect_uri': self.redirect_uri,
            'scope': 'openid profile w_member_social email'
        }
        if state:
            params['state'] = state
        return f"{self.AUTH_URL}?{urlencode(params)}"
        
    def get_access_token(self, authorization_code):
        data = {
            'grant_type': 'authorization_code',
            'code': authorization_code,
            'client_id': self.client_id,
            'client_secret': self.client_secret,
            'redirect_uri': self.redirect_uri
        }
        headers = {
            'Content-Type': 'application/x-www-form-urlencoded'
        }
        response = requests.post(self.TOKEN_URL, data=data, headers=headers)
        response.raise_for_status()
        return response.json()
        
    def get_profile(self, access_token):
        headers = {
            'Authorization': f'Bearer {access_token}',
            'X-Restli-Protocol-Version': '2.0.0'
        }
        # Get basic profile using OpenID Connect userinfo endpoint
        response = requests.get(
            'https://api.linkedin.com/v2/userinfo',
            headers=headers
        )
        response.raise_for_status()
        return response.json()
        
    def create_post(self, access_token, author_urn, text, image_url=None):
        """
        Creates a post on LinkedIn using the stable v2 UGC Posts API.
        Handles both personal profiles and organization pages.
        """
        is_org = "organization" in author_urn

        # Guard: never send a blank post to LinkedIn
        if not text or not text.strip():
            raise ValueError("Post content is empty. Generate content before publishing.")

        commentary = text[:2900] if len(text) > 2900 else text

        headers = {
            'Authorization': f'Bearer {access_token}',
            'Content-Type': 'application/json',
            'X-Restli-Protocol-Version': '2.0.0'
        }

        share_content = {
            "shareCommentary": {
                "text": commentary
            },
            "shareMediaCategory": "NONE"
        }

        if image_url:
            try:
                image_urn = self._upload_image(access_token, author_urn, image_url)
                share_content["shareMediaCategory"] = "IMAGE"
                share_content["media"] = [
                    {
                        "status": "READY",
                        "description": {"text": "Information and insights shared directly from the dashboard."},
                        "media": image_urn,
                        "title": {"text": "Shared via PostGenius AI"}
                    }
                ]
            except Exception as e:
                with open('linkedin_debug.log', 'a', encoding='utf-8') as f:
                    f.write(f"--- IMAGE ASSET POST FALLBACK ({datetime.now().isoformat()}) ---\n")
                    f.write(f"Error: {str(e)}\nUsing article preview fallback.\n")
                share_content["shareMediaCategory"] = "ARTICLE"
                share_content["media"] = [
                    {
                        "status": "READY",
                        "originalUrl": image_url,
                        "title": {"text": "Shared via PostGenius AI"},
                        "description": {"text": "Information and insights shared directly from the dashboard."}
                    }
                ]

        payload = {
            "author": author_urn,
            "lifecycleState": "PUBLISHED",
            "specificContent": {
                "com.linkedin.ugc.ShareContent": share_content
            },
            "visibility": {
                "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"
            }
        }

        try:
            with open('linkedin_debug.log', 'a', encoding='utf-8') as f:
                f.write(f"\n--- UGC POST ATTEMPT ---\n")
                f.write(f"Author: {author_urn} | IsOrg: {is_org}\n")
                f.write(f"Payload: {payload}\n")

            response = requests.post(
                'https://api.linkedin.com/v2/ugcPosts',
                headers=headers,
                json=payload
            )

            with open('linkedin_debug.log', 'a', encoding='utf-8') as f:
                f.write(f"UGC API Response ({response.status_code}): {response.text[:1000]}\n")

            if response.status_code in [200, 201]:
                return response.headers.get('x-restli-id') or response.json().get('id')

            response.raise_for_status()

        except Exception as e:
            with open('linkedin_debug.log', 'a', encoding='utf-8') as f:
                f.write(f"UGC POST ERROR: {str(e)}\n")
            raise e

    def _upload_image(self, access_token, author_urn, image_url):
        """
        Downloads an image from URL and uploads it to LinkedIn as a media asset.
        Returns the media URN.
        """
        try:
            img_resp = requests.get(image_url, timeout=30)
            img_resp.raise_for_status()
            img_data = img_resp.content
        except Exception as e:
            raise Exception(f"Image download failed: {str(e)}")

        headers = {
            'Authorization': f'Bearer {access_token}',
            'Content-Type': 'application/json',
            'X-Restli-Protocol-Version': '2.0.0'
        }

        init_payload = {
            "registerUploadRequest": {
                "owner": author_urn,
                "recipes": ["urn:li:digitalmediaRecipe:feedshare-image"],
                "serviceRelationships": [
                    {
                        "identifier": "urn:li:userGeneratedContent",
                        "relationshipType": "OWNER"
                    }
                ]
            }
        }

        init_resp = requests.post(
            'https://api.linkedin.com/v2/assets?action=registerUpload',
            headers=headers,
            json=init_payload
        )
        init_resp.raise_for_status()
        init_data = init_resp.json()

        upload_mechanism = init_data['value']['uploadMechanism']['com.linkedin.digitalmedia.uploading.MediaUploadHttpRequest']
        upload_url = upload_mechanism['uploadUrl']
        image_urn = init_data['value']['asset']

        upload_headers = {
            'Authorization': f'Bearer {access_token}',
            'Content-Type': 'application/octet-stream'
        }
        upload_resp = requests.put(upload_url, headers=upload_headers, data=img_data)
        upload_resp.raise_for_status()

        return image_urn

    def get_organizations(self, access_token):
        """
        Fetches organizations where the user has a role.
        """
        headers = {
            'Authorization': f'Bearer {access_token}',
            'X-Restli-Protocol-Version': '2.0.0'
        }
        # Fetch organization ACLs
        response = requests.get(
            f"{self.API_BASE}/organizationalEntityAcls?q=roleAssignee",
            headers=headers
        )
        response.raise_for_status()
        data = response.json()
        
        org_urns = [item['organizationalTarget'] for item in data.get('elements', [])]
        
        # Now fetch organization details (name, logo) for each URN
        org_details = []
        for urn in org_urns:
            try:
                # urn is like 'urn:li:organization:12345'
                # We need to extract the ID part or use the whole URN in some endpoints
                org_id = urn.split(':')[-1]
                res = requests.get(
                    f"{self.API_BASE}/organizations/{org_id}",
                    headers=headers
                )
                if res.ok:
                    details = res.json()
                    org_details.append({
                        'id': urn,
                        'name': details.get('localizedName', 'Unknown Page'),
                        'vanityName': details.get('vanityName'),
                        'logo': '' # Logo fetching is more complex, skip for now
                    })
            except:
                continue
                
        return org_details
