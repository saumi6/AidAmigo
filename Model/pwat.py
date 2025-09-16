import cv2
import sys
from deepskin import wound_segmentation, evaluate_PWAT_score

def get_pwat_score(image_path):
    """Get the PWAT score for a wound image and return it as an integer."""
    try:
        # Load the image
        img = cv2.imread(image_path)[..., ::-1]  # BGR to RGB
        
        # Get wound segmentation mask
        mask = wound_segmentation(
            img=img,
            tol=0.5,
            verbose=False,
        )
        
        # Calculate PWAT score
        pwat = evaluate_PWAT_score(
            img=img,
            mask=mask,
            verbose=False,
        )
        
        # Round PWAT score to integer
        return round(max(0, pwat))
        
    except Exception as e:
        return f"Error: {str(e)}"

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python get_pwat.py <image_path>")
        sys.exit(1)
    
    image_path = sys.argv[1]
    pwat = get_pwat_score(image_path)
    print(pwat)